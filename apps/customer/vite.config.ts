import { defineConfig, type PluginOption } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'node:path';

/**
 * Diz qual dos dois apps acabou de subir.
 *
 * Painel e app do cliente sao parecidos e ficam em portas vizinhas. Sem isto,
 * basta a porta estar ocupada para voce achar que abriu um e estar olhando o
 * outro — foi exatamente o que aconteceu ao testar o QR de adesao.
 */
const identificaApp: PluginOption = {
  name: 'identifica-app',
  configureServer(server) {
    server.httpServer?.once('listening', () => {
      console.log(`\n  \x1b[7m  APP DO CLIENTE  \x1b[0m  porta 5174\n`);
    });
  },
};

export default defineConfig({
  plugins: [react(), identificaApp],
  resolve: {
    alias: {
      '@fidelidade/card-renderer': path.resolve(
        __dirname,
        '../../packages/card-renderer/src/index.ts',
      ),
    },
  },
  server: {
    port: 5174,
    // strictPort: sem isto, com a porta ocupada o Vite sobe na seguinte e voce
    // acaba com DUAS instancias do mesmo app. Melhor falhar e dizer o motivo.
    strictPort: true,
    // host: aceita conexoes da rede local, para abrir no celular e ler o QR.
    host: true,
    proxy: { '/api': 'http://localhost:8080' },
  },
});
