from __future__ import annotations

from fastapi import HTTPException, status


class AppError(HTTPException):
    """Erro de dominio com codigo estavel, para o front tratar sem parsear texto."""

    def __init__(self, code: str, detail: str, status_code: int):
        super().__init__(status_code=status_code, detail={"code": code, "message": detail})


class NotFound(AppError):
    def __init__(self, detail: str = "recurso nao encontrado", code: str = "not_found"):
        super().__init__(code, detail, status.HTTP_404_NOT_FOUND)


class Forbidden(AppError):
    def __init__(self, detail: str = "sem permissao", code: str = "forbidden"):
        super().__init__(code, detail, status.HTTP_403_FORBIDDEN)


class Unauthorized(AppError):
    def __init__(self, detail: str = "credenciais invalidas", code: str = "unauthorized"):
        super().__init__(code, detail, status.HTTP_401_UNAUTHORIZED)


class Conflict(AppError):
    def __init__(self, detail: str, code: str = "conflict"):
        super().__init__(code, detail, status.HTTP_409_CONFLICT)


class BadRequest(AppError):
    def __init__(self, detail: str, code: str = "bad_request"):
        super().__init__(code, detail, status.HTTP_400_BAD_REQUEST)


class TooManyRequests(AppError):
    def __init__(self, detail: str, code: str = "rate_limited"):
        super().__init__(code, detail, status.HTTP_429_TOO_MANY_REQUESTS)
