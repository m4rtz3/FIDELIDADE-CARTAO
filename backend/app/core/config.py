from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "fidelidade-api"
    environment: str = "development"

    # postgresql+asyncpg://user:pass@host:5432/db
    database_url: str = (
        "postgresql+asyncpg://fidelidade:fidelidade@localhost:5432/fidelidade"
    )
    # Alembic usa driver síncrono; derivado automaticamente se não setado.
    database_url_sync: str | None = None

    db_echo: bool = False
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # Usuário de aplicação que sofre RLS (NÃO pode ser superuser nem dono das
    # tabelas — o Postgres ignora policies para esses).
    db_app_role: str = "fidelidade_app"

    # Janelas dos tokens de carimbo
    store_qr_ttl_seconds: int = 120
    # Janela do QR rotativo do cliente, em segundos.
    # 30s era curto demais na pratica: a pessoa abre o QR e ainda espera na
    # fila. Cada valor aqui e um equilibrio — janela maior e mais confortavel,
    # mas um print de tela tambem vale por mais tempo. Com verify_rotating_code
    # aceitando 1 janela para tras e uma para frente, a validade real e ate 3x
    # este numero.
    customer_qr_period_seconds: int = 90

    # Auth
    # Valor obviamente falso de proposito: `validar_para_producao()` recusa
    # subir com ele fora de desenvolvimento. Um segredo padrao que "parece
    # aleatorio" e pior — passa despercebido e permite forjar qualquer token.
    jwt_secret: str = "INSEGURO-trocar-em-producao"
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 60
    customer_token_ttl_minutes: int = 60 * 24 * 30  # app do cliente fica logado

    # Consulta do CNPJ na Receita.
    # Desligar so faz sentido em teste automatizado e desenvolvimento local:
    # o e2e gera CNPJs sinteticos, que existem matematicamente mas nao na
    # Receita. Em producao a propriedade abaixo ignora este valor.
    cnpj_lookup_enabled: bool = True

    # Verificacao em duas etapas no login do cliente.
    # Sem ela, saber o telefone de alguem da acesso a carteira dessa pessoa.
    # Em producao a propriedade `exigir_otp` ignora este valor e sempre exige.
    otp_enabled: bool = False

    # Qual provedor envia o codigo. "log" (padrao) so escreve no log — serve
    # para desenvolvimento, nunca para producao. "auto" escolhe SMS para
    # telefone e e-mail para e-mail. Ver app/services/otp_providers.py.
    otp_provider: str = "log"

    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_from_number: str | None = None

    sendgrid_api_key: str | None = None
    sendgrid_from_email: str | None = None

    # Armazenamento de imagens do editor. Em producao, troque por bucket
    # (S3/GCS) — o disco local nao sobrevive a deploy em container.
    assets_dir: str = "var/assets"

    # URLs dos apps (usadas nos QRs e links)
    customer_app_url: str = "http://localhost:5174"
    merchant_app_url: str = "http://localhost:5173"

    # CORS
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:5174"]

    @property
    def consultar_cnpj_online(self) -> bool:
        """
        Em producao a consulta e SEMPRE ligada, mesmo que o .env diga o
        contrario. Uma variavel de ambiente esquecida nao pode virar porta
        aberta para CNPJ inventado.
        """
        if self.environment.lower() in ("production", "producao", "prod"):
            return True
        return self.cnpj_lookup_enabled

    @property
    def exigir_otp(self) -> bool:
        """
        Em producao o OTP e SEMPRE obrigatorio.

        Como no caso do CNPJ: uma variavel de ambiente esquecida nao pode
        virar porta aberta para a carteira dos clientes.
        """
        if self.em_producao:
            return True
        return self.otp_enabled

    @property
    def em_producao(self) -> bool:
        return self.environment.lower() in ("production", "producao", "prod")

    def validar_para_producao(self) -> list[str]:
        """
        Problemas que impedem subir em producao.

        Roda no startup e derruba a aplicacao se achar algo. Falhar no boot e
        muito melhor do que descobrir meses depois que o sistema rodou com o
        segredo de exemplo.
        """
        problemas: list[str] = []

        if "INSEGURO" in self.jwt_secret or len(self.jwt_secret) < 32:
            problemas.append(
                "JWT_SECRET esta com o valor de exemplo ou e curto demais. "
                "Gere um: python -c \"import secrets; print(secrets.token_urlsafe(48))\""
            )

        if not self.cnpj_lookup_enabled:
            problemas.append(
                "CNPJ_LOOKUP_ENABLED=false em producao: CNPJ inventado passaria "
                "so com os digitos verificadores."
            )

        if self.otp_provider == "log":
            problemas.append(
                "OTP_PROVIDER=log em producao: os codigos ficariam so no log do "
                "servidor, e ninguem os receberia de verdade. Configure twilio, "
                "sendgrid ou auto."
            )

        for url in (self.customer_app_url, self.merchant_app_url):
            if url.startswith("http://") and "localhost" not in url:
                problemas.append(
                    f"{url} usa HTTP. Sem HTTPS, o token trafega em claro e a "
                    "camera do navegador nao funciona (exige contexto seguro)."
                )

        if any("localhost" in origem for origem in self.cors_origins):
            problemas.append(
                "CORS_ORIGINS ainda inclui localhost. Deixe so os dominios reais."
            )

        if "fidelidade:fidelidade@" in self.database_url:
            problemas.append("DATABASE_URL usa a senha de exemplo do banco.")

        return problemas

    @property
    def sync_dsn(self) -> str:
        if self.database_url_sync:
            return self.database_url_sync
        return self.database_url.replace("+asyncpg", "+psycopg")


    @property
    def url_do_painel(self) -> str:
        """
        URL do painel, usada no QR que o cliente mostra ao atendente.

        Deliberadamente SEM troca de IP, ao contrario do QR de adesao. Quem
        escaneia aqui e o atendente, no balcao — mesmo computador que roda o
        painel — entao `localhost` e o certo, e ainda por cima e contexto
        seguro no navegador (`crypto.randomUUID` e camera so funcionam em
        HTTPS ou localhost).

        Se os atendentes usarem celular, defina MERCHANT_APP_URL no .env com o
        IP ou dominio da loja.
        """
        return self.merchant_app_url

    @property
    def url_do_app_do_cliente(self) -> str:
        """
        URL que vai dentro do QR de adesao.

        `localhost` no QR nao funciona: quem escaneia e o CELULAR, e para ele
        `localhost` e o proprio aparelho. Em desenvolvimento trocamos por um
        endereco da rede local, para dar para testar de verdade com o celular
        no mesmo Wi-Fi. Em producao, `customer_app_url` ja e o dominio real e
        nada disso acontece.
        """
        return self._com_ip_de_rede(self.customer_app_url)

    def _com_ip_de_rede(self, url: str) -> str:
        if "localhost" not in url and "127.0.0.1" not in url:
            return url
        ip = descobrir_ip_local()
        if ip is None:
            return url
        return url.replace("localhost", ip).replace("127.0.0.1", ip)


def descobrir_ip_local() -> str | None:
    """
    IP da maquina na rede local (192.168.x.x, 10.x.x.x...).

    Abre um socket UDP para um endereco externo — nada e enviado, mas o sistema
    operacional escolhe a interface de saida, e e dela que queremos o IP. E
    mais confiavel que resolver o hostname, que costuma devolver 127.0.0.1.
    """
    import socket

    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
        return ip if ip and not ip.startswith("127.") else None
    except Exception:
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()