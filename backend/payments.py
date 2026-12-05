import os
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID

import requests
from flask import Blueprint, abort, current_app, g, jsonify
from sqlalchemy.exc import IntegrityError

from security import db, json_object, login_required, rate_limit, security_event

payments = Blueprint('payments', __name__, url_prefix='/api/support')
FLOW_ID = re.compile(r'pfw_[A-Za-z0-9_-]+')


class Support(db.Model):
    __tablename__ = 'board_supports'
    id = db.Column(db.String(36), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('board_users.id'), nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False)
    flow_id = db.Column(db.String(255), unique=True)
    status = db.Column(db.String(16), nullable=False, default='pending')
    created_at = db.Column(
        db.DateTime, nullable=False,
        default=lambda: datetime.now(timezone.utc).replace(tzinfo=None),
    )

    def summary(self):
        return {'id': self.id, 'amount': self.amount, 'status': self.status}


def init_payments(app):
    public_key = os.getenv('PAYJP_PUBLIC_KEY', '')
    secret_key = os.getenv('PAYJP_SECRET_KEY', '')
    if public_key or secret_key:
        for mode in ('test', 'live'):
            if public_key.startswith(f'pk_{mode}_') and secret_key.startswith(f'sk_{mode}_'):
                if mode == 'live' and not app.config['SESSION_COOKIE_SECURE']:
                    raise ValueError('Live PAY.JP keys require HTTPS')
                break
        else:
            raise ValueError('Set both PAY.JP keys for the same mode')
    app.config.update(PAYJP_PUBLIC_KEY=public_key, PAYJP_SECRET_KEY=secret_key)
    app.register_blueprint(payments)


def provider_flow(flow_id=None, *, support=None):
    url = 'https://api.pay.jp/v2/payment_flows'
    headers = {'Authorization': f"Bearer {current_app.config['PAYJP_SECRET_KEY']}"}
    try:
        if flow_id:
            response = requests.get(f'{url}/{flow_id}', headers=headers, timeout=(4, 10), allow_redirects=False)
        else:
            headers['Idempotency-Key'] = support.id
            response = requests.post(
                url, headers=headers, timeout=(4, 10), allow_redirects=False,
                json={
                    'amount': support.amount,
                    'currency': 'jpy',
                    'payment_method_types': ['card'],
                    'payment_method_options': {'card': {'request_three_d_secure': 'any'}},
                },
            )
        if not response.ok or response.is_redirect:
            security_event('payment_provider_error', provider_status=response.status_code)
        else:
            flow = response.json()
            if isinstance(flow, dict):
                return flow
    except (requests.RequestException, ValueError):
        security_event('payment_provider_error')
    abort(502, description='PAY.JPとの通信に失敗しました。時間をおいて決済状況を確認してください。')


def verify_flow(flow, support):
    flow_id = flow.get('id')
    if (
        not isinstance(flow_id, str) or not FLOW_ID.fullmatch(flow_id)
        or (support.flow_id and flow_id != support.flow_id)
        or flow.get('amount') != support.amount or flow.get('currency') != 'jpy'
    ):
        security_event('payment_mismatch')
        abort(502, description='決済情報を確認できませんでした。')
    return flow_id


def save_status(support, flow):
    if flow.get('status') in {'succeeded', 'canceled'} and support.status == 'pending':
        support.status = flow['status']
    db.session.commit()


def require_payments():
    if not current_app.config['PAYJP_SECRET_KEY']:
        abort(503, description='現在、支援決済を利用できません。')


@payments.get('/config')
def configuration():
    key = current_app.config['PAYJP_PUBLIC_KEY']
    return jsonify(enabled=bool(key), test_mode=key.startswith('pk_test_'))


@payments.get('')
@login_required
def history():
    recent = db.session.scalars(
        db.select(Support).where(Support.user_id == g.user.id)
        .order_by(Support.created_at.desc()).limit(10)
    )
    return jsonify([support.summary() for support in recent])


@payments.post('')
@login_required
def create():
    require_payments()
    data = json_object()
    amount = data.get('amount')
    if type(amount) is not int or not 100 <= amount <= 10000:
        abort(400, description='支援金額は100〜10,000円の整数で入力してください。')
    attempt_id = data.get('id')
    try:
        if str(UUID(attempt_id, version=4)) != attempt_id:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        abort(400, description='決済の識別子が正しくありません。')

    rate_limit('payment_source', g.source, 30, 3600)
    rate_limit('payment_account', g.user.id, 15, 3600)
    support = db.session.get(Support, attempt_id)
    if support is None:
        support = Support(id=attempt_id, user_id=g.user.id, amount=amount)
        db.session.add(support)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            support = db.get_or_404(Support, attempt_id)
    if support.user_id != g.user.id:
        abort(404)
    if support.amount != amount:
        abort(409, description='決済の金額は変更できません。')
    if support.status != 'pending':
        return jsonify(support.summary())

    if support.flow_id:
        flow = provider_flow(support.flow_id)
    else:
        age = datetime.now(timezone.utc).replace(tzinfo=None) - support.created_at
        if age >= timedelta(hours=23):
            abort(409, description='この手続きの有効期限が切れました。')
        flow = provider_flow(support=support)

    support.flow_id = verify_flow(flow, support)
    save_status(support, flow)
    result = support.summary()
    if support.status == 'pending' and flow.get('status') in {'requires_payment_method', 'requires_confirmation'}:
        if not isinstance(flow.get('client_secret'), str) or not flow['client_secret']:
            abort(502, description='決済フォームを準備できませんでした。')
        result.update(client_secret=flow['client_secret'], public_key=current_app.config['PAYJP_PUBLIC_KEY'])
    return jsonify(result)


@payments.post('/<uuid:attempt_id>/status')
@login_required
def status(attempt_id):
    require_payments()
    support = db.session.scalar(db.select(Support).where(
        Support.id == str(attempt_id), Support.user_id == g.user.id,
    ))
    if support is None:
        abort(404)
    if support.status == 'pending' and support.flow_id:
        rate_limit('payment_status', g.user.id, 30, 600)
        flow = provider_flow(support.flow_id)
        verify_flow(flow, support)
        save_status(support, flow)
    return jsonify(support.summary())

