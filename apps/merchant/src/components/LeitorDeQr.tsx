import { useCallback, useEffect, useRef, useState } from 'react';

/**
 * Leitor de QR pela câmera.
 *
 * DUAS IMPLEMENTAÇÕES, POR NECESSIDADE
 *
 * `BarcodeDetector` é nativo do navegador: sem download, sem custo de bundle,
 * e a decodificação roda em código nativo. Mas ainda não existe em todo lugar
 * — Safari no iOS, notadamente, não tem. Quando falta, carregamos `jsQR` sob
 * demanda (só nesse caso, para não pesar o bundle de quem não precisa).
 *
 * CONTEXTO SEGURO
 *
 * `getUserMedia` só funciona em HTTPS ou localhost. Abrir o painel pelo IP da
 * rede em HTTP faz a câmera simplesmente não existir — e o erro que o
 * navegador dá é pouco claro, então detectamos isso antes e explicamos.
 */

interface Props {
  aoLer: (texto: string) => void;
  aoFechar: () => void;
  titulo?: string;
}

type Estado = 'iniciando' | 'lendo' | 'erro';

// Detector nativo, quando existe.
declare global {
  interface Window {
    BarcodeDetector?: {
      new (options?: { formats: string[] }): {
        detect: (fonte: CanvasImageSource) => Promise<{ rawValue: string }[]>;
      };
      getSupportedFormats?: () => Promise<string[]>;
    };
  }
}

export function LeitorDeQr({ aoLer, aoFechar, titulo = 'Aponte para o QR' }: Props) {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const pararRef = useRef(false);

  const [estado, setEstado] = useState<Estado>('iniciando');
  const [erro, setErro] = useState<string>('');

  const encerrar = useCallback(() => {
    pararRef.current = true;
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
  }, []);

  useEffect(() => {
    pararRef.current = false;

    const iniciar = async () => {
      // Contexto seguro: sem isso a câmera nem aparece, e o erro do navegador
      // não diz o motivo.
      if (!window.isSecureContext) {
        setEstado('erro');
        setErro(
          'A câmera exige HTTPS. Abra por localhost ou configure um certificado — ' +
            'por enquanto, digite o código no campo abaixo.',
        );
        return;
      }
      if (!navigator.mediaDevices?.getUserMedia) {
        setEstado('erro');
        setErro('Este navegador não dá acesso à câmera. Digite o código no campo abaixo.');
        return;
      }

      let stream: MediaStream;
      try {
        stream = await navigator.mediaDevices.getUserMedia({
          // facingMode 'environment': câmera traseira no celular, que é a que
          // aponta para o QR. Sem isso abre a frontal.
          video: { facingMode: { ideal: 'environment' } },
          audio: false,
        });
      } catch (e) {
        setEstado('erro');
        const nome = (e as DOMException)?.name;
        setErro(
          nome === 'NotAllowedError'
            ? 'Permissão de câmera negada. Libere nas configurações do navegador ou digite o código.'
            : nome === 'NotFoundError'
              ? 'Nenhuma câmera encontrada neste aparelho. Digite o código abaixo.'
              : 'Não deu para abrir a câmera. Digite o código abaixo.',
        );
        return;
      }

      if (pararRef.current) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }

      streamRef.current = stream;
      const video = videoRef.current;
      if (!video) return;
      video.srcObject = stream;
      await video.play().catch(() => undefined);
      setEstado('lendo');

      const detector = window.BarcodeDetector
        ? new window.BarcodeDetector({ formats: ['qr_code'] })
        : null;

      // Sem detector nativo: jsQR sob demanda, para não pesar o bundle de
      // quem tem o nativo.
      let jsQR: typeof import('jsqr').default | null = null;
      if (!detector) {
        try {
          jsQR = (await import('jsqr')).default;
        } catch {
          setEstado('erro');
          setErro('Não deu para carregar o leitor. Digite o código abaixo.');
          return;
        }
      }

      const procurar = async () => {
        if (pararRef.current) return;
        const v = videoRef.current;
        if (!v || v.readyState < 2) {
          requestAnimationFrame(procurar);
          return;
        }

        try {
          if (detector) {
            const achados = await detector.detect(v);
            if (achados.length > 0) {
              encerrar();
              aoLer(achados[0].rawValue);
              return;
            }
          } else if (jsQR) {
            const canvas = canvasRef.current;
            if (canvas) {
              const ctx = canvas.getContext('2d', { willReadFrequently: true });
              if (ctx) {
                canvas.width = v.videoWidth;
                canvas.height = v.videoHeight;
                ctx.drawImage(v, 0, 0, canvas.width, canvas.height);
                const imagem = ctx.getImageData(0, 0, canvas.width, canvas.height);
                const achado = jsQR(imagem.data, imagem.width, imagem.height, {
                  inversionAttempts: 'dontInvert',
                });
                if (achado?.data) {
                  encerrar();
                  aoLer(achado.data);
                  return;
                }
              }
            }
          }
        } catch {
          // Quadro ruim (foco, luz): ignora e tenta o próximo.
        }

        requestAnimationFrame(procurar);
      };

      void procurar();
    };

    void iniciar();
    return encerrar;
  }, [aoLer, encerrar]);

  return (
    <div className="cartela overflow-hidden">
      <div className="flex items-center justify-between border-b border-papel-borda px-4 py-3">
        <h3 className="font-display font-bold text-tinta-forte">{titulo}</h3>
        <button
          onClick={() => {
            encerrar();
            aoFechar();
          }}
          className="text-sm text-tinta underline underline-offset-4"
        >
          Fechar
        </button>
      </div>

      {estado === 'erro' ? (
        <p className="p-5 text-sm text-grafite/70">{erro}</p>
      ) : (
        <div className="relative bg-grafite">
          <video
            ref={videoRef}
            playsInline
            muted
            className="block max-h-[60vh] w-full object-cover"
          />
          <canvas ref={canvasRef} className="hidden" />

          {/* Moldura de mira: sem ela a pessoa não sabe onde encaixar o QR. */}
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <div className="h-48 w-48 rounded-lg border-4 border-papel/70 shadow-[0_0_0_9999px_rgba(0,0,0,0.35)]" />
          </div>

          {estado === 'iniciando' && (
            <p className="absolute inset-x-0 bottom-3 text-center text-sm text-papel">
              Abrindo a câmera…
            </p>
          )}
        </div>
      )}
    </div>
  );
}

export default LeitorDeQr;
