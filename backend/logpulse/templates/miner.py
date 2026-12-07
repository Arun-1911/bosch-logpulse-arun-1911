"""Drain3 template mining with a declared, versioned configuration.

Templates are mined *online* in ``event_seq`` (chronological) order. The template id stored for an
event is the Drain cluster it joined when it arrived, so it depends only on that event and earlier
ones. The template *text* keeps generalising as later lines arrive; the stored text is the final one
and is used for display only.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass

from drain3 import TemplateMiner
from drain3.drain import Drain
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

PARAM = "<*>"
logging.getLogger("drain3").setLevel(logging.WARNING)  # it logs every miner start at INFO

# Masks are applied in order, before tokenisation. They are generic (identifiers, addresses,
# numbers), declared up front and identical for every dataset unless a dataset adds its own.
GENERIC_MASKS: tuple[tuple[str, str], ...] = (
    ("uuid", r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"),
    ("hex_id", r"\b[0-9a-fA-F]{32}\b"),
    ("ip", r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"),
    ("hex", r"\b0x[0-9a-fA-F]+\b"),
    ("hex_word", r"\b(?=[0-9a-fA-F]{8,}\b)[0-9a-fA-F]*\d[0-9a-fA-F]*\b"),
    ("dotted_value", r"(?<=\.\.)[0-9a-fA-F]+\b"),  # "field name........0" register dumps
    ("path", r"(?<![\w<])/[^\s\"',]+"),
    ("number", r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?![\w.])"),
)


@dataclass(frozen=True)
class MinerConfig:
    name: str
    sim_th: float = 0.5
    depth: int = 4
    max_children: int = 100
    masks: tuple[tuple[str, str], ...] = GENERIC_MASKS
    # Text removed before mining because the parser already extracted it into its own column.
    strip: tuple[tuple[str, str], ...] = ()

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def config_hash(self) -> str:
        return hashlib.sha256(json.dumps(self.as_dict(), sort_keys=True).encode()).hexdigest()[:12]


CONFIGS: dict[str, MinerConfig] = {
    "openstack": MinerConfig(
        name="logpulse-openstack-v1",
        depth=5,  # published logparser benchmark setting for OpenStack
        strip=(("instance_prefix", r"^\[instance: [0-9a-fA-F-]{36}\]\s*"),),
    ),
    "bgl": MinerConfig(
        name="logpulse-bgl-v1",
        masks=(("core_file", r"core\.\d+"), *GENERIC_MASKS),
    ),
}

# How each configuration was chosen; shown next to its accuracy so the scores are read correctly.
SELECTION_NOTES: dict[str, str] = {
    "openstack": (
        "Adjusted after inspecting grouping errors on this 2k sample: the '[instance: <uuid>]' prefix "
        "(already extracted as session_id) is removed before mining, and depth is set to 5, the published "
        "logparser benchmark value. Because the sample informed these choices, OpenStack scores are "
        "optimistic."
    ),
    "bgl": (
        "Generic masks plus the published benchmark 'core.N' mask and depth 4, not tuned on this sample. "
        "After the first full run, the bare-hex and dotted-value masks and mask-aware similarity were "
        "added because register dumps produced about 2,000 single-use templates; that check used the "
        "full log, not the annotations, and left the 2k scores within 0.015."
    ),
}


def config_for(dataset_id: str) -> MinerConfig:
    return CONFIGS[dataset_id]


class MaskAwareDrain(Drain):
    """Drain whose similarity counts a masked token against a template parameter as a match.

    Stock Drain3 never counts a template's ``<*>`` position as similar while mining, so messages
    made mostly of masked values (register dumps, bare numbers) can never reach the threshold and
    each opens its own cluster. A token the masks already marked as a parameter is known to be
    variable, so it now matches a parameter position. A concrete word against ``<*>`` still does not.
    """

    def get_seq_distance(self, seq1, seq2, include_params: bool):  # noqa: ANN001
        if len(seq1) == 0:
            return 1.0, 0
        sim = params = 0
        for template_token, token in zip(seq1, seq2, strict=True):
            if template_token == self.param_str:
                params += 1
                if include_params or token == self.param_str:
                    sim += 1
            elif template_token == token:
                sim += 1
        return sim / len(seq1), params


def build_miner(cfg: MinerConfig) -> TemplateMiner:
    c = TemplateMinerConfig()
    c.profiling_enabled = False
    c.drain_sim_th = cfg.sim_th
    c.drain_depth = cfg.depth
    c.drain_max_children = cfg.max_children
    c.parametrize_numeric_tokens = True
    c.mask_prefix, c.mask_suffix = "<", ">"
    c.masking_instructions = [MaskingInstruction(pattern, "*") for _, pattern in cfg.masks]
    miner = TemplateMiner(config=c)
    miner.drain.__class__ = MaskAwareDrain  # same state, patched similarity only
    return miner


def template_id(cluster_id: int) -> str:
    return f"T{cluster_id}"


def mine(messages: Iterable[str | None], cfg: MinerConfig) -> tuple[list[str], dict[str, str]]:
    """Assign a template id to each message, in order.

    Returns the per-message ids and the final template text of every id.
    """
    miner = build_miner(cfg)
    ids: list[str] = []
    add = miner.add_log_message
    strip = [re.compile(p) for _, p in cfg.strip]
    for msg in messages:
        text = msg or ""
        for rx in strip:
            text = rx.sub("", text)
        ids.append(template_id(add(text)["cluster_id"]))
    texts = {template_id(c.cluster_id): c.get_template() for c in miner.drain.clusters}
    return ids, texts
