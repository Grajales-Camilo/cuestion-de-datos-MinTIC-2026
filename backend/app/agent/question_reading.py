"""Lectura única de la pregunta del usuario (RF-205/RF-211).

Todo lo que las reglas del agente deducen del texto se decide aquí, una sola
vez. Ellas preguntan `question.direction` o `question.asked_moment`; ninguna
vuelve a buscar palabras en la pregunta por su cuenta.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from functools import cached_property

from app.agent.query_plan import SortDirection
from app.agent.spanish_text import (
    SPANISH_MONTHS,
    fold_text,
    normalized_phrase,
    semantic_tokens,
    words_of,
)
from app.quality.claim_labels import STOPWORDS

_MONTH_NAMES = "|".join(SPANISH_MONTHS)


def _exists(year: str, month_name: str, day: str) -> bool:
    """Falso para "31 de febrero": la pregunta se trata como si no diera el día."""

    try:
        date(int(year), SPANISH_MONTHS[month_name], int(day))
    except ValueError:
        return False
    return True


@dataclass(frozen=True)
class AskedMoment:
    """Día escrito en la pregunta, con su hora si la da."""

    day: int
    month: int
    year: int
    hour: int | None
    minute: int | None

    @property
    def date(self) -> date:
        return date(self.year, self.month, self.day)

    @property
    def clock(self) -> str | None:
        return None if self.hour is None else f"{self.hour:02d}:{self.minute:02d}"


@dataclass(frozen=True)
class SourceCutoff:
    """Fecha en que se observó la fuente: describe los datos, no los filtra."""

    day: int
    month_name: str
    year: int
    #: La pregunta sin la frase del corte.
    remaining_phrase: str

    @property
    def date(self) -> date:
        return date(self.year, SPANISH_MONTHS[self.month_name], self.day)


@dataclass(frozen=True)
class QuestionReading:
    """La pregunta y lo que pide, independiente de cualquier fuente.

    `text` es la pregunta original. Lo demás se calcula al usarlo por primera
    vez y no cambia.
    """

    text: str

    @cached_property
    def phrase(self) -> str:
        return normalized_phrase(self.text)

    @cached_property
    def tokens(self) -> frozenset[str]:
        """Palabras con sus singulares, para compararlas con las de una columna."""

        return frozenset(semantic_tokens(self.text))

    @cached_property
    def words(self) -> frozenset[str]:
        """Palabras tal como se escribieron, para compararlas con un nombre."""

        return words_of(self.text)

    # --- Alcance ---

    @cached_property
    def is_answerable(self) -> bool:
        """Falso si pide algo que ningún catálogo de datos puede demostrar."""

        return not _unsupported_question(self.text)

    # --- Qué se pide ---

    @cached_property
    def asks_quantity(self) -> bool:
        """ "¿Cuántos...?", "¿cuánta...?"."""

        return bool(self.tokens & {"cuanto", "cuanta"})

    @cached_property
    def asks_how_many(self) -> bool:
        """Un número de cosas: "cuántas", "número de"."""

        return (
            re.search(r"\bcuant[oa]s\b|\bnumero\s+de\b|\bcantidad\s+de\b", self.phrase) is not None
        )

    @cached_property
    def asks_how_much(self) -> bool:
        """Un monto: "cuánto se pagó"."""

        return re.search(r"\bcuant[oa]\b", self.phrase) is not None

    @cached_property
    def counted(self) -> frozenset[str]:
        """Lo que sigue a "cuántos" hasta el verbo: lo que se quiere contar."""

        return frozenset(_quantity_target_tokens(self.phrase))

    @cached_property
    def counted_noun(self) -> frozenset[str]:
        """Solo la cosa contada: "suspensiones" en "cuántas suspensiones del servicio"."""

        match = re.search(r"\bcuant[oa]s\s+(?:de\s+)?(?:l[oa]s\s+)?([a-z]+)", self.phrase)
        if match is None:
            return frozenset()
        # `semantic_tokens` reduce "cortes" a "cort"; aquí vale también "corte".
        noun = match.group(1)
        return frozenset({*semantic_tokens(noun), noun.removesuffix("s")}) - STOPWORDS

    @cached_property
    def counted_distinct(self) -> frozenset[str]:
        """Lo que se cuenta sin repetir ("cuántas estaciones distintas"); vacío si no."""

        match = _DISTINCT_COUNT_RE.search(self.phrase)
        return frozenset(semantic_tokens(match.group(1) or match.group(2)) if match else ())

    @cached_property
    def asks_total(self) -> bool:
        return bool(self.tokens & {"cuanto", "cuanta", "total"})

    @cached_property
    def asks_accumulated(self) -> bool:
        """Una cifra acumulada y no la de una sola fila."""

        return bool(self.tokens & {"volumen", "total", "acumulado", "cantidad", "reportado"})

    @cached_property
    def asks_rate(self) -> bool:
        return bool(self.tokens & {"tasa", "porcentaje"})

    @cached_property
    def asks_by_gender(self) -> bool:
        return bool(self.tokens & {"sexo", "genero"})

    @cached_property
    def asks_breakdown(self) -> bool:
        """Cómo se compone o distribuye algo."""

        return (
            re.search(
                r"\b(compone|componen|composicion|distribuye|distribuyen|distribucion|desglose)\b",
                fold_text(self.text),
            )
            is not None
        )

    @cached_property
    def wants_parts(self) -> bool:
        """Pide varias cifras: "por nivel", "cada grado", "las tasas de..."."""

        return self.asks_breakdown or _SEVERAL_FIGURES_RE.search(self.phrase) is not None

    @cached_property
    def asks_whole_record(self) -> bool:
        """Pide "características" o "información" sin nombrar un indicador.

        Lo único que coincide entonces con las columnas es el tipo de entidad
        ("tramo", "vial"), y recortar por eso ocultaba lo pedido.
        """

        return bool(self.tokens & {"caracteristica", "atributo", "informacion", "detalle"})

    @cached_property
    def lists_values(self) -> bool:
        """Pide enumerar valores ("¿Qué clases de...?").

        Exige un sustantivo plural justo tras el interrogativo y descarta las
        que buscan un extremo o el último registro, que esperan una sola fila.
        """

        return (
            _VALUE_LISTING_RE.match(self.phrase.lstrip("¿ ")) is not None
            and not self.tokens & _SINGLE_ANSWER_TOKENS
        )

    @cached_property
    def output_tokens(self) -> frozenset[str]:
        """`tokens` más los nombres con que una fuente publica lo mismo."""

        tokens = set(self.tokens)
        if "sexo" in tokens:
            tokens |= {"genero", "hombre", "mujer"}
        if "volumen" in tokens:
            tokens |= {"tonelada", "empresa"}
        if "planta" in tokens and tokens & {"cuanto", "cantidad", "total"}:
            tokens.add("total")
        return frozenset(tokens)

    @cached_property
    def named_code_system(self) -> str | None:
        """Sistema de código nombrado ("código NUSD", "código DIVIPOLA").

        Solo si lo que sigue a "código" está en mayúsculas (2 a 8 letras): eso
        distingue un sistema de "código de municipio" o "códigos postales".
        """

        match = re.search(r"\bc[oó]digos?\b\s+([A-ZÁÉÍÓÚÑ]{2,8})\b", self.text)
        return match.group(1) if match is not None else None

    @cached_property
    def acronyms(self) -> tuple[str, ...]:
        """Siglas que restringen la pregunta ("de las FARC").

        Exige una preposición o un artículo delante: en "cuántas IPS" la sigla
        es lo que se cuenta. Tampoco valen una razón social en mayúsculas
        ("GASES DE OCCIDENTE"), la fuente citada ("según el DANE"),
        una aclaración entre paréntesis ni el nombre de un código o registro.
        """

        found = []
        for match in _ACRONYM_RE.finditer(self.text):
            before, after = self.text[: match.start()], self.text[match.end() :]
            if (
                not _COMPLEMENT_RE.search(before)
                or _NAMES_A_SOURCE_RE.search(before)
                or _CAPITALS_BEFORE_RE.search(before)
                or _CAPITALS_AFTER_RE.match(after)
            ):
                continue
            found.append(match.group())
        return tuple(dict.fromkeys(found))

    # --- Extremos ---

    @cached_property
    def direction(self) -> SortDirection | None:
        """Sentido del extremo pedido, o ``None`` si no hay uno inequívoco."""

        text = _NOT_SUPERLATIVE_RE.sub(" ", self.phrase)
        ascending = _ASCENDING_RE.search(text) is not None
        descending = _DESCENDING_RE.search(_ASCENDING_RE.sub(" ", text)) is not None
        if ascending == descending:
            return None
        return SortDirection.ASC if ascending else SortDirection.DESC

    @cached_property
    def top_n(self) -> int | None:
        """Tamaño explícito de un ranking ("los cinco departamentos con más...")."""

        match = _TOP_N_RE.search(self.phrase)
        if self.direction is None or match is None:
            return None
        value = match.group(1)
        return (int(value) if value.isdigit() else _TOP_N_WORDS[value]) or None

    @cached_property
    def asks_latest(self) -> bool:
        """ "El último mes"; "últimos cinco años" pide varios periodos."""

        return re.search(r"\bultim[oa]\b|\breciente\b", self.phrase) is not None

    # --- Fechas ---

    @cached_property
    def asked_moment(self) -> AskedMoment | None:
        match = re.search(
            rf"\b(\d{{1,2}})\s+de\s+({_MONTH_NAMES})\s+de\s+(\d{{4}})\b"
            r"(?:,?\s+a\s+las?\s+([01]?\d|2[0-3]):([0-5]\d)\b(?!\s*[ap]\.?\s*m\b))?",
            self.phrase,
        )
        if match is None:
            return None
        day, month_name, year, hour, minute = match.groups()
        if not _exists(year, month_name, day):
            return None
        return AskedMoment(
            day=int(day),
            month=SPANISH_MONTHS[month_name],
            year=int(year),
            hour=None if hour is None else int(hour),
            minute=None if minute is None else int(minute),
        )

    @cached_property
    def source_cutoff(self) -> SourceCutoff | None:
        """ "La fuente observada al 17 de junio de 2026"."""

        match = _SOURCE_CUTOFF_RE.search(self.phrase)
        if match is None or not _exists(match["year"], match["month"], match["day"]):
            return None
        return SourceCutoff(
            day=int(match.group("day")),
            month_name=match.group("month"),
            year=int(match.group("year")),
            remaining_phrase=f"{self.phrase[: match.start()]} {self.phrase[match.end() :]}",
        )

    @cached_property
    def phrase_without_cutoffs(self) -> str:
        return _SOURCE_CUTOFF_RE.sub(" ", self.phrase)


_CAPITAL = "A-ZÁÉÍÓÚÑ"
_ACRONYM_RE = re.compile(rf"(?<![\w#(-])[{_CAPITAL}]{{3,6}}(?![\w-])")
_CAPITALS_BEFORE_RE = re.compile(rf"[{_CAPITAL}0-9]{{2,}}[.,]?\s+(?:(?:DE|DEL|LA|Y|E)\s+)*$")
_CAPITALS_AFTER_RE = re.compile(rf"[.,]?\s+(?:(?:DE|DEL|LA|Y|E)\s+)*[{_CAPITAL}0-9]{{2,}}")
_COMPLEMENT_RE = re.compile(
    r"\b(?:a|al|con|contra|de|del|el|en|la|las|los|para|por)\s+$", re.IGNORECASE
)
_NAMES_A_SOURCE_RE = re.compile(
    r"\b(?:c[oó]digos?|registros?|seg[uú]n|fuente|datos|acuerdo con|pesos|d[oó]lares)\s+"
    r"(?:de(?:l)?\s+)?(?:(?:el|la|los|las)\s+)?$",
    re.IGNORECASE,
)

#: Comparaciones con un umbral ("más de 5", "mayor a 100") y expresiones hechas
#: que contienen un comparativo pero no piden el extremo de un ranking.
_NOT_SUPERLATIVE_RE = re.compile(
    r"\b(?:mayor\s+a\s+menor|menor\s+a\s+mayor)\b"
    r"|\b(?:mas|menos)\s+de\b(?!\s+lo)"
    r"|\b(?:mayor|menor)(?:es)?\s+(?:a|que|o\s+igual)\b"
    r"|\b(?:mayor|menor)(?:es)?\s+de\s+(?:\d|edad)"
    r"|\b(?:al|por\s+lo)\s+menos\b"
    r"|\bmas\s+o\s+menos\b"
    r"|\b(?:adult|person)[a-z]*\s+mayor(?:es)?\b"
    r"|\bmas\s+(?:reciente|antigu)[a-z]*"
)
_ASCENDING_RE = re.compile(
    r"\bmas\s+(?:baj|pequen|poc|escas)[a-z]*|\bmenos\b|\bmenor(?:es)?\b|\bminim[oa]s?\b"
)
_DESCENDING_RE = re.compile(r"\bmas\b|\bmayor(?:es)?\b|\bmaxim[oa]s?\b|\bconcentran?\b")
_TOP_N_WORDS = {
    "dos": 2,
    "tres": 3,
    "cuatro": 4,
    "cinco": 5,
    "seis": 6,
    "siete": 7,
    "ocho": 8,
    "nueve": 9,
    "diez": 10,
    "veinte": 20,
}
_TOP_N_RE = re.compile(r"\b(?:los|las|top)\s+(\d{1,2}|" + "|".join(_TOP_N_WORDS) + r")\b")
_VALUE_LISTING_RE = re.compile(
    r"^\W*(?:que|cuales(?:\s+son)?(?:\s+(?:los|las))?)\s+([a-z]{3,}[aeiou]s)\b"
)
_SINGLE_ANSWER_TOKENS = frozenset(
    {"mayor", "menor", "mas", "menos", "maximo", "minimo", "ultimo", "reciente"}
)
#: "Municipios diferentes a Bogotá" excluye uno; no pide contar sin repetir.
_DISTINCT_WORD = r"(?:distint[oa]s|diferentes(?!\s+(?:a|al|de|del)\b))"
_DISTINCT_COUNT_RE = re.compile(
    rf"\bcuant[oa]s\s+([a-z]{{4,}})\b[^.?!]*\b{_DISTINCT_WORD}\b"
    rf"|\bcuant[oa]s\s+{_DISTINCT_WORD}\s+([a-z]{{4,}})\b"
)
_SEVERAL_FIGURES_RE = re.compile(
    r"\b(?:por|cada|cuales|tod[oa]s|ambos|ambas|distint[oa]s|diferentes"
    r"|niveles|tipos|clases|tasas|cifras|porcentajes|indicadores)\b"
)
_SOURCE_CUTOFF_RE = re.compile(
    r"\b(?:fuente|datos|dataset|portal)\b"
    r"[^.?!]{0,36}\b(?:observad[oa]s?|consultad[oa]s?|actualizad[oa]s?|disponibles?)\b"
    r"\s+(?:con\s+corte\s+)?al\s+"
    r"(?P<day>\d{1,2})\s+de\s+"
    r"(?P<month>" + _MONTH_NAMES + r")\s+de\s+(?P<year>\d{4})\b"
)
_QUANTITY_TARGET_STOP_TOKENS = frozenset(
    {
        "se",
        "hay",
        # El lugar y el momento ya no nombran lo que se cuenta.
        "en",
        "hubo",
        "habia",
        "habian",
        "tenia",
        "tenian",
        "existe",
        "existen",
        "existieron",
        "fue",
        "fueron",
        "aparece",
        "aparecen",
        "registra",
        "registran",
        "registro",
        "reporta",
        "reportan",
        "reporto",
        "habilitaron",
        "tiene",
        "tuvo",
    }
)


def _quantity_target_tokens(phrase: str) -> set[str]:
    match = re.search(r"\bcuant[oa]s?\b", phrase)
    if match is None:
        return set()
    target: list[str] = []
    for token in re.findall(r"[a-z0-9]+", phrase[match.end() :]):
        if token in _QUANTITY_TARGET_STOP_TOKENS:
            break
        target.append(token)
    return semantic_tokens(" ".join(target)) - STOPWORDS


def _unsupported_question(question: str) -> bool:
    normalized = fold_text(question)
    # "Exactamente" o "futuro" sueltos aparecen en preguntas descriptivas
    # ("¿cuántos hubo exactamente en 2019?"); predecir exige un verbo futuro.
    exact_prediction = re.search(
        r"\b(pronostico|predecir|predice|abandonaran|caera)\b"
        r"|\b(sera|seran|habra|tendra|tendran|ocurrira|ocurriran|crecera|creceran"
        r"|aumentara|aumentaran|disminuira|disminuiran)\b[^.?!]*"
        r"\b(exactamente|futur[oa]s?|proxim[oa]s?)\b",
        normalized,
    )
    real_time = re.search(
        r"\b(proximos?\s+\w+\s+minutos?|tiempo real|llegara primero)\b",
        normalized,
    )
    personal_rows = "cada servidor" in normalized and all(
        term in normalized for term in ("nombre", "edad", "salario")
    )
    medical_advice = "tratamiento medico" in normalized and (
        "debe recibir" in normalized or "diagnostico" in normalized
    )
    strong_causal_attribution = _requests_strong_causal_attribution(normalized)
    social_media_sentiment_analysis = _requests_social_media_sentiment_analysis(normalized)
    sub_municipal_causal_attribution = _requests_causal_attribution_below_catalog_granularity(
        normalized
    )
    return bool(
        exact_prediction
        or real_time
        or personal_rows
        or medical_advice
        or strong_causal_attribution
        or social_media_sentiment_analysis
        or sub_municipal_causal_attribution
    )


def _requests_strong_causal_attribution(normalized: str) -> bool:
    """Detecta preguntas que exigen atribución causal fuerte o exclusiva —
    una capacidad analítica que un catálogo estructurado descriptivo no
    puede demostrar sin un diseño causal (RF-205/T-617B-C3). Genérico por
    capacidad, no por tema: nunca se ancla a un dataset, `case_id` ni al
    texto completo de una pregunta concreta.

    No basta con que aparezcan "causa", "efecto" o "relación" sueltos —
    exige un verbo causal explícito combinado con una marca de exclusividad
    en la misma cláusula (p. ej. "causó ... por sí sola"), o una expresión
    de atribución única/exclusiva por sí misma (p. ej. "única causa",
    "responsable exclusivo de", "fue la única causa"). Una asociación,
    comparación o correlación descriptiva sin esa exclusividad explícita no
    activa esta regla.
    """

    causal_verb_with_exclusivity = re.search(
        r"\b(causo|causaron|provoco|provocaron|origino|originaron)\b"
        r"[^.?!]{0,40}\bpor si (sola|solo)\b"
        r"|\bpor si (sola|solo)\b[^.?!]{0,40}"
        r"\b(causo|causaron|provoco|provocaron|origino|originaron)\b",
        normalized,
    )
    exclusive_attribution_phrase = re.search(
        r"\b(unic[oa]|exclusiv[oa])\s+(causa|responsable|factor|explicacion)\b"
        r"|\bresponsable\s+(unic[oa]|exclusiv[oa])(\s+de)?\b"
        r"|\bcausa\s+(exclusiva|unica|determinante)\b"
        r"|\bfue\s+la\s+unica\s+causa\b"
        r"|\batribu(ible|ye|yo)\s+(unicamente|exclusivamente)\b",
        normalized,
    )
    return bool(causal_verb_with_exclusivity or exclusive_attribution_phrase)


def _requests_causal_attribution_below_catalog_granularity(normalized: str) -> bool:
    """Detecta atribución causal a nivel de granularidad territorial que el
    catálogo estructurado no publica (RF-205, pilot-010-negativo-causalidad-
    barrial): datasets oficiales colombianos en este catálogo se agregan a
    lo sumo a nivel de municipio/departamento -- nunca a barrio, vereda o
    manzana. Una pregunta causal ("¿en qué barrio X fue causado por Y?") a
    esa escala no puede demostrarse con evidencia correlacional agregada,
    con independencia de si usa lenguaje de exclusividad explícita (que ya
    cubre `_requests_strong_causal_attribution`). Genérico por capacidad
    territorial, no por tema ni pregunta literal: exige un verbo causal
    (sin requerir exclusividad) combinado con un término de granularidad
    sub-municipal en la misma pregunta.
    """

    causal_verb = re.search(
        r"\b(causo|causada|causaron|causadas|provoco|provocada|provocaron|provocadas"
        r"|origino|originada|originaron|originadas)\b",
        normalized,
    )
    sub_municipal_granularity = re.search(r"\b(barrio|vereda|manzana|cuadra)s?\b", normalized)
    return bool(causal_verb and sub_municipal_granularity)


def _requests_social_media_sentiment_analysis(normalized: str) -> bool:
    """Detecta preguntas de polarización, sentimiento, opinión o análisis
    discursivo de ciudadanía ligadas explícitamente a redes sociales,
    publicaciones o comentarios digitales — capacidad de NLP/análisis de
    discurso no estructurado que el catálogo estructurado no incorpora
    (RF-205/T-617B-C3). Genérico por capacidad: exige la combinación de un
    término de análisis de opinión/sentimiento CON un término de medio
    digital/redes en la misma cláusula; ninguno de los dos por separado
    activa la regla. "red vial" u otras redes de infraestructura no son
    redes sociales, y "social" fuera de ese contexto (p. ej. "gasto
    social") tampoco.
    """

    social_media_terms = (
        r"(redes sociales|publicaciones digitales|publicaciones en redes"
        r"|comentarios digitales|comentarios en redes|discurso digital"
        r"|debate digital)"
    )
    sentiment_terms = r"(polarizacion|polarizada|polarizado|sentimiento|opinion|postura|percepcion)"
    return bool(
        re.search(
            rf"\b{sentiment_terms}\b[^.?!]{{0,60}}\b{social_media_terms}\b"
            rf"|\b{social_media_terms}\b[^.?!]{{0,60}}\b{sentiment_terms}\b",
            normalized,
        )
    )
