module.exports = {
  devServer: {
    host: '0.0.0.0',
    port: 8080,
    proxy: { '/api': { target: 'http://localhost:5000' } },
    client: {
      webSocketURL: 'auto://0.0.0.0:0/ws'
    }
  },
  transpileDependencies: true
}

