"""Montagem do programa: o ÚNICO lugar que cria as peças e as liga.

Cria UMA `ApiCadenciada` e entrega a mesma instância a todos os fluxos
(catálogo, conversa, histórico, devolução e registro de venda), para o limite
de 1 requisição por segundo valer entre eles. Nenhum outro módulo deve criar
`ApiCadenciada`.

100% integrado à API RevGás (sem banco/arquivo local e sem LLM).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Mapping

from revgas_chatbot.api_revgas.api import ApiRevGas, Relogio
from revgas_chatbot.api_revgas.api_cadenciada import ApiCadenciada
from revgas_chatbot.api_revgas.api_http import ApiRevGasHttp, MonitorApi
from revgas_chatbot.config import carregar_pagamentos
from revgas_chatbot.conversa.conversa import Conversa, Dependencias
from revgas_chatbot.devolucao.devolucao import Devolucao
from revgas_chatbot.relogio import RelogioDoSistema
from revgas_chatbot.vendas.catalogo_api import carregar_catalogo_da_api
from revgas_chatbot.vendas.historico import HistoricoDeVendas
from revgas_chatbot.vendas.registro import RegistradorDeVendas, VendaReal

PASTA_CONFIG = Path(__file__).resolve().parents[2] / "config"
ESTABELECIMENTO = 2580  # estabelecimento técnico da RevGás

def _orientacoes_de_seguranca(arquivo: Path) -> str:
    """Texto do vazamento. Vazio ou sem o número dos Bombeiros (193) → erro."""
    texto = arquivo.read_text(encoding="utf-8").strip()
    if not texto or "193" not in texto:
        raise ValueError(
            f"{arquivo.name}: as orientações de segurança para vazamento estão vazias "
            "ou não têm o telefone dos Bombeiros (193)"
        )
    return texto


AVISO_VENDA_REAL = (
    "VENDA REAL LIGADA: clientes e vendas reais no estabelecimento "
    f"{ESTABELECIMENTO} (sem avisar entregadores)."
)
AVISO_ENTREGADORES = (
    "ATENÇÃO: cada pedido confirmado AVISA os entregadores do estabelecimento "
    f"{ESTABELECIMENTO} (broadcast NEW_SALE)."
)


class ConfiguracaoInvalida(ValueError):
    """Mensagem com o NOME da variável, nunca o valor."""


@dataclass(frozen=True)
class ConfigVendaReal:
    """Venda real no 2580 (URL e chave da API RevGás vindas do .env)."""

    url: str
    chave: str = field(repr=False)
    cliente_demo: int | None = None  # opcional: se None, usa /v1/customers real
    avisar_entregadores: bool = False  # --avisar-entregadores: broadcast NEW_SALE


def config_venda_real(ambiente: Mapping[str, str]) -> ConfigVendaReal:
    valores = {n: (ambiente.get(n) or "").strip() for n in ("REVGAS_API_KEY", "REVGAS_API_URL")}
    faltam = [nome for nome, valor in valores.items() if not valor]
    if faltam:
        raise ConfiguracaoInvalida("faltam no .env: " + ", ".join(faltam))
    if not valores["REVGAS_API_URL"].startswith("https://"):
        raise ConfiguracaoInvalida("REVGAS_API_URL precisa começar com https://")
    return ConfigVendaReal(url=valores["REVGAS_API_URL"], chave=valores["REVGAS_API_KEY"], cliente_demo=None)


@dataclass(frozen=True)
class Programa:
    """O programa montado: cria conversas e diz se a venda real está ligada."""

    dependencias: Dependencias
    venda_real: bool = False
    avisar_entregadores: bool = False
    monitor_api: MonitorApi = field(default_factory=MonitorApi)

    def __call__(self, telefone: str, *, numero_confiavel: bool = True) -> Conversa:
        return Conversa(telefone, self.dependencias, numero_confiavel=numero_confiavel)


def montar(
    pasta_dados: Path | None = None,
    *,
    relogio: Relogio | None = None,
    api: ApiRevGas | None = None,
    pasta_config: Path = PASTA_CONFIG,
    venda_real: ConfigVendaReal | None = None,
) -> Programa:
    """Liga as peças e devolve o programa (catálogo carregado da API RevGás, sem fila local)."""
    _ = pasta_dados
    seguranca = _orientacoes_de_seguranca(pasta_config / "seguranca.txt")
    relogio = relogio or RelogioDoSistema()
    monitor = MonitorApi()
    if api is None:
        if venda_real is None:
            raise ConfiguracaoInvalida("sem configuração da API RevGás (REVGAS_API_KEY / REVGAS_API_URL)")
        api = ApiRevGasHttp(venda_real.url, venda_real.chave, monitor=monitor)
    cadenciada = ApiCadenciada(api, relogio)  # a única do programa
    catalogo = carregar_catalogo_da_api(cadenciada, ESTABELECIMENTO)
    if catalogo is None:
        raise ConfiguracaoInvalida("o catálogo não veio da API RevGás (GET /products e /deals)")
    pagamentos = carregar_pagamentos(pasta_config / "pagamentos.json")
    cliente_fixo = venda_real.cliente_demo if venda_real else None
    historico = HistoricoDeVendas(
        api=cadenciada,
        relogio=relogio,
        cliente_fixo=cliente_fixo,
        catalogo=catalogo,
    )
    dependencias = Dependencias(
        api=cadenciada,
        registrador=RegistradorDeVendas(
            api=cadenciada,
            relogio=relogio,
            catalogo=catalogo,
            pagamentos_permitidos=pagamentos,
            establishment_id=ESTABELECIMENTO,
            venda_real=VendaReal(
                cliente_fixo=venda_real.cliente_demo,
                broadcast="NEW_SALE" if venda_real.avisar_entregadores else "NONE",
            )
            if venda_real
            else None,
        ),
        catalogo=catalogo,
        pagamentos=pagamentos,
        seguranca=seguranca,
        devolucao=Devolucao(
            api=cadenciada,
            relogio=relogio,
            cliente_fixo=cliente_fixo,
            catalogo=catalogo,
        ),
        historico=historico,
    )
    return Programa(
        dependencias=dependencias,
        venda_real=venda_real is not None,
        avisar_entregadores=bool(venda_real and venda_real.avisar_entregadores),
        monitor_api=monitor,
    )


def confirmar_aviso(ler: Callable[[str], str], escrever: Callable[[str], None], digitado: str | None = None) -> None:
    """--avisar-entregadores: mostra o aviso e só segue se a pessoa digitar AVISAR."""
    escrever(f"*** {AVISO_ENTREGADORES} ***")
    if digitado is None:
        digitado = ler("Para confirmar, digite AVISAR: ")
    if (digitado or "").strip() != "AVISAR":
        raise ConfiguracaoInvalida("confirmação não recebida: digite AVISAR para ligar o aviso aos entregadores")


def montar_do_ambiente(
    pasta_dados: Path | None, ambiente: Mapping[str, str], *, avisar_entregadores: bool = False
) -> Programa:
    """Montagem do comando: sempre a API RevGás real, configurada pelo .env."""
    config = config_venda_real(ambiente)
    if avisar_entregadores:
        config = replace(config, avisar_entregadores=True)
    return montar(pasta_dados, venda_real=config)
