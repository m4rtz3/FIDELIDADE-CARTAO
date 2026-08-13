"""
Schema do design do cartão (o JSON do Canvas).

ESPELHO de packages/card-renderer/src/schema.ts. Se mexer aqui, mexa lá.
O servidor valida antes de gravar para que o app do cliente nunca receba um
design que o renderer não consegue desenhar.

Coordenadas são absolutas dentro do viewport do canvas (padrão 640x400),
e o renderer escala por viewBox. Assim o mesmo JSON serve editor, app e PDF.
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

HexColor = Annotated[str, Field(pattern=r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6,8})$")]


class _Layer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64)
    x: float = 0
    y: float = 0
    rotation: float = 0
    opacity: float = Field(default=1, ge=0, le=1)
    locked: bool = False


class RectLayer(_Layer):
    type: Literal["rect"] = "rect"
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    fill: HexColor = "#000000"
    stroke: HexColor | None = None
    stroke_width: float = Field(default=0, ge=0, alias="strokeWidth")
    corner_radius: float = Field(default=0, ge=0, alias="cornerRadius")


class EllipseLayer(_Layer):
    type: Literal["ellipse"] = "ellipse"
    radius_x: float = Field(gt=0, alias="radiusX")
    radius_y: float = Field(gt=0, alias="radiusY")
    fill: HexColor = "#000000"
    stroke: HexColor | None = None
    stroke_width: float = Field(default=0, ge=0, alias="strokeWidth")


class TextLayer(_Layer):
    type: Literal["text"] = "text"
    text: str = Field(max_length=280)
    font_size: float = Field(default=16, gt=0, le=200, alias="fontSize")
    font_family: str = Field(default="Inter", max_length=64, alias="fontFamily")
    font_weight: int = Field(default=400, ge=100, le=900, alias="fontWeight")
    fill: HexColor = "#111111"
    align: Literal["left", "center", "right"] = "left"
    width: float | None = Field(default=None, gt=0)


class ImageLayer(_Layer):
    type: Literal["image"] = "image"
    # URL de asset já hospedado por nós. Nunca aceite URL externa arbitrária:
    # o app do cliente renderiza isso e viraria vetor de tracking/SSRF.
    asset_id: str = Field(max_length=128, alias="assetId")
    width: float = Field(gt=0)
    height: float = Field(gt=0)
    corner_radius: float = Field(default=0, ge=0, alias="cornerRadius")


class StampGridLayer(_Layer):
    """
    Os quadradinhos. É UMA camada só — a contagem vem de `stamp_goal`,
    não do design, senão dá pra dessincronizar regra e desenho.
    """

    type: Literal["stampGrid"] = "stampGrid"
    columns: int = Field(default=5, ge=1, le=10)
    cell_size: float = Field(default=48, gt=0, alias="cellSize")
    gap: float = Field(default=8, ge=0)
    shape: Literal["circle", "square", "rounded", "star", "heart"] = "circle"
    empty_fill: HexColor = Field(default="#ffffff", alias="emptyFill")
    empty_stroke: HexColor = Field(default="#d4d4d8", alias="emptyStroke")
    filled_fill: HexColor = Field(default="#16a34a", alias="filledFill")
    filled_icon: str | None = Field(default=None, max_length=8, alias="filledIcon")
    # Texto/valor por quadrado: {"3": "Brinde!", "10": "R$ 50"}
    cell_labels: dict[str, str] = Field(default_factory=dict, alias="cellLabels")
    label_fill: HexColor = Field(default="#52525b", alias="labelFill")

    @field_validator("cell_labels")
    @classmethod
    def _validate_labels(cls, v: dict[str, str]) -> dict[str, str]:
        for key, label in v.items():
            if not key.isdigit() or not (1 <= int(key) <= 100):
                raise ValueError(f"indice de quadrado invalido: {key!r}")
            if len(label) > 40:
                raise ValueError("rotulo de quadrado passa de 40 caracteres")
        return v


Layer = Annotated[
    Union[RectLayer, EllipseLayer, TextLayer, ImageLayer, StampGridLayer],
    Field(discriminator="type"),
]


class Canvas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    width: float = Field(default=640, ge=200, le=2000)
    height: float = Field(default=400, ge=120, le=2000)
    background: HexColor = "#ffffff"
    corner_radius: float = Field(default=16, ge=0, alias="cornerRadius")


class CardDesign(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    version: Literal[1] = 1
    canvas: Canvas = Field(default_factory=Canvas)
    layers: list[Layer] = Field(default_factory=list, max_length=60)

    @field_validator("layers")
    @classmethod
    def _one_grid_and_unique_ids(cls, v: list) -> list:
        ids = [layer.id for layer in v]
        if len(ids) != len(set(ids)):
            raise ValueError("ids de camada duplicados")
        grids = sum(1 for layer in v if layer.type == "stampGrid")
        if grids > 1:
            raise ValueError("o cartao so pode ter uma grade de selos")
        return v

    def has_stamp_grid(self) -> bool:
        return any(layer.type == "stampGrid" for layer in self.layers)


def default_design(stamp_goal: int = 10) -> CardDesign:
    """Design inicial de um rascunho novo — a loja abre o editor com algo pronto."""
    columns = 5 if stamp_goal % 5 == 0 else 4
    return CardDesign(
        canvas=Canvas(),
        layers=[
            TextLayer(id="titulo", type="text", text="Cartao Fidelidade", x=32, y=32, fontSize=28, fontWeight=700),
            TextLayer(id="premio", type="text", text="Complete e ganhe seu premio", x=32, y=72, fontSize=14, fill="#71717a"),
            StampGridLayer(id="selos", type="stampGrid", x=32, y=120, columns=columns),
        ],
    )
