<#
.SYNOPSIS
    Equivalente do Makefile para Windows / PowerShell.

.EXAMPLE
    .\make.ps1 setup
    .\make.ps1 db
    .\make.ps1 migrate
    .\make.ps1 api
    .\make.ps1 front
    .\make.ps1 test

.NOTES
    Se o PowerShell recusar executar o script, libere para a sessao atual:
        Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
#>

param(
    [Parameter(Position = 0)]
    [ValidateSet('setup', 'db', 'migrate', 'api', 'front', 'test', 'clean', 'help')]
    [string]$Tarefa = 'help'
)

$ErrorActionPreference = 'Stop'
$Raiz = $PSScriptRoot
$Venv = Join-Path $Raiz 'backend\.venv\Scripts\Activate.ps1'

function Ativar-Venv {
    if (-not (Test-Path $Venv)) {
        Write-Host "venv nao encontrada. Rode primeiro: .\make.ps1 setup" -ForegroundColor Red
        exit 1
    }
    . $Venv
}

switch ($Tarefa) {

    'setup' {
        Write-Host '==> Criando venv e instalando dependencias Python' -ForegroundColor Cyan
        Push-Location (Join-Path $Raiz 'backend')
        python -m venv .venv
        . .\.venv\Scripts\Activate.ps1
        python -m pip install --upgrade pip
        pip install -r requirements.txt

        if (-not (Test-Path '.env')) {
            Copy-Item '.env.example' '.env'
            Write-Host '    .env criado a partir do .env.example' -ForegroundColor Green
        }
        Pop-Location

        Write-Host '==> Instalando dependencias do front' -ForegroundColor Cyan
        Push-Location $Raiz
        npm install
        Pop-Location

        Write-Host 'Pronto. Proximo passo: .\make.ps1 db' -ForegroundColor Green
    }

    'db' {
        Write-Host '==> Subindo o Postgres' -ForegroundColor Cyan
        Push-Location (Join-Path $Raiz 'backend')
        docker compose up -d db
        Pop-Location
        Write-Host 'Aguardando o banco aceitar conexao...' -ForegroundColor Cyan
        Start-Sleep -Seconds 6
    }

    'migrate' {
        Push-Location (Join-Path $Raiz 'backend')
        Ativar-Venv

        Write-Host '==> Aplicando migrations' -ForegroundColor Cyan
        alembic upgrade head

        # Sem esta role a aplicacao conecta como superuser, e o Postgres ignora
        # RLS para superuser — o isolamento entre lojas viraria decoracao.
        Write-Host '==> Criando a role restrita da aplicacao' -ForegroundColor Cyan
        Get-Content 'scripts\setup_app_role.sql' |
            docker compose exec -T db psql -U fidelidade -d fidelidade

        Pop-Location
    }

    'api' {
        Write-Host '==> API em http://localhost:8080/docs' -ForegroundColor Cyan
        Push-Location (Join-Path $Raiz 'backend')
        Ativar-Venv
        uvicorn app.main:app --reload --port 8080
        Pop-Location
    }

    'front' {
        Write-Host '==> Painel :5173  |  App do cliente :5174' -ForegroundColor Cyan
        # Cada app numa janela propria: no PowerShell, rodar os dois na mesma
        # trava o terminal e voce perde o log de um deles.
        Start-Process powershell -ArgumentList '-NoExit', '-Command', "cd '$Raiz'; npm run dev:merchant"
        Start-Process powershell -ArgumentList '-NoExit', '-Command', "cd '$Raiz'; npm run dev:customer"
    }

    'test' {
        Push-Location (Join-Path $Raiz 'backend')
        Ativar-Venv

        Write-Host '==> Validacoes de CNPJ e senha (nao precisa de banco)' -ForegroundColor Cyan
        python -m scripts.test_validacoes

        Write-Host '==> Isolamento (conecta com a role restrita)' -ForegroundColor Cyan
        python -m scripts.test_isolation

        Write-Host '==> End-to-end (precisa da API no ar em outro terminal)' -ForegroundColor Cyan
        python -m scripts.test_e2e
        Pop-Location

        Write-Host '==> Typecheck do front' -ForegroundColor Cyan
        Push-Location $Raiz
        npm run typecheck

        Write-Host '==> Teste do renderer (SVG a prova de design invalido)' -ForegroundColor Cyan
        npm run test:renderer
        Pop-Location
    }

    'clean' {
        Get-ChildItem -Path $Raiz -Include '__pycache__' -Recurse -Directory |
            Remove-Item -Recurse -Force
        Get-ChildItem -Path (Join-Path $Raiz 'apps') -Include 'dist' -Recurse -Directory |
            Remove-Item -Recurse -Force
        Write-Host 'Limpo.' -ForegroundColor Green
    }

    default {
        Write-Host @'
Tarefas disponiveis:

  .\make.ps1 setup     Cria a venv, instala Python e Node, gera o .env
  .\make.ps1 db        Sobe o Postgres via Docker
  .\make.ps1 migrate   Aplica as migrations e cria a role restrita
  .\make.ps1 api       Sobe a API em :8080
  .\make.ps1 front     Abre os dois apps em janelas separadas
  .\make.ps1 test      Validacoes + isolamento + e2e + typecheck
  .\make.ps1 clean     Remove __pycache__ e dist

Ordem na primeira vez: setup -> db -> migrate -> api

O Docker Desktop precisa estar aberto antes do 'db'.
'@
    }
}
