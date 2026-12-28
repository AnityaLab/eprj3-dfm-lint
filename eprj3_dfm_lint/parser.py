"""Parser for JLCEDA Pro .eprj3 ZIP project archives (project.json + PCB/*.epcb JSONL)."""

import json
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Tuple


@dataclass
class Track:
    id: str
    net: str
    layer: str
    x1: float
    y1: float
    x2: float
    y2: float
    width_mm: float


@dataclass
class Via:
    id: str
    net: str
    x: float
    y: float
    drill_mm: float
    outer_mm: float


@dataclass
class Pad:
    id: str
    net: str
    layer: str
    x: float
    y: float
    width_mm: float
    height_mm: float


@dataclass
class SilkItem:
    id: str
    layer: str
    x: float
    y: float
    width_mm: float
    height_mm: float


@dataclass
class DiffPairSpec:
    name: str
    pos_net: str
    neg_net: str
    target_z_diff_ohm: float
    spacing_mm: float
    max_skew_mm: float = 0.127


@dataclass
class PowerNetSpec:
    net: str
    current_a: float
    max_dt_c: float = 20.0


@dataclass
class Eprj3Board:
    project_name: str
    stackup_id: str
    board_bbox_mm: Tuple[float, float, float, float]  # (min_x, min_y, max_x, max_y)
    tracks: List[Track] = field(default_factory=list)
    vias: List[Via] = field(default_factory=list)
    pads: List[Pad] = field(default_factory=list)
    silks: List[SilkItem] = field(default_factory=list)
    diff_pairs: List[DiffPairSpec] = field(default_factory=list)
    power_nets: List[PowerNetSpec] = field(default_factory=list)


def parse_eprj3(archive_path: Path) -> Eprj3Board:
    """Parse a .eprj3 ZIP archive containing project.json and PCB/*.epcb JSON-Lines records."""
    path = Path(archive_path)
    if not path.exists():
        raise FileNotFoundError(f"Missing .eprj3 archive: {path}")

    with zipfile.ZipFile(path, "r") as zf:
        names = zf.namelist()
        if "project.json" not in names:
            raise ValueError(f"Invalid .eprj3 archive (missing project.json): {path.name}")
        proj_meta: Dict[str, Any] = json.loads(zf.read("project.json").decode("utf-8"))
        epcb_files = [n for n in names if n.startswith("PCB/") and n.endswith(".epcb")]
        if not epcb_files:
            raise ValueError(f"Invalid .eprj3 archive (no PCB/*.epcb file): {path.name}")

        board = Eprj3Board(
            project_name=proj_meta.get("name", path.stem),
            stackup_id=proj_meta.get("stackup", "JLC04161H-7628"),
            board_bbox_mm=tuple(proj_meta.get("board_bbox_mm", [0.0, 0.0, 60.0, 40.0])),
        )

        raw_lines = zf.read(epcb_files[0]).decode("utf-8").splitlines()
        for line in raw_lines:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            rtype = rec.get("type")
            if rtype == "TRACK":
                board.tracks.append(
                    Track(
                        id=rec["id"], net=rec["net"], layer=rec["layer"],
                        x1=float(rec["x1"]), y1=float(rec["y1"]),
                        x2=float(rec["x2"]), y2=float(rec["y2"]),
                        width_mm=float(rec["width_mm"]),
                    )
                )
            elif rtype == "VIA":
                board.vias.append(
                    Via(
                        id=rec["id"], net=rec["net"],
                        x=float(rec["x"]), y=float(rec["y"]),
                        drill_mm=float(rec["drill_mm"]), outer_mm=float(rec["outer_mm"]),
                    )
                )
            elif rtype == "PAD":
                board.pads.append(
                    Pad(
                        id=rec["id"], net=rec["net"], layer=rec["layer"],
                        x=float(rec["x"]), y=float(rec["y"]),
                        width_mm=float(rec["width_mm"]), height_mm=float(rec["height_mm"]),
                    )
                )
            elif rtype == "SILK":
                board.silks.append(
                    SilkItem(
                        id=rec["id"], layer=rec["layer"],
                        x=float(rec["x"]), y=float(rec["y"]),
                        width_mm=float(rec["width_mm"]), height_mm=float(rec["height_mm"]),
                    )
                )
            elif rtype == "DIFF_PAIR":
                board.diff_pairs.append(
                    DiffPairSpec(
                        name=rec["name"], pos_net=rec["pos_net"], neg_net=rec["neg_net"],
                        target_z_diff_ohm=float(rec["target_z_diff_ohm"]),
                        spacing_mm=float(rec["spacing_mm"]),
                        max_skew_mm=float(rec.get("max_skew_mm", 0.127)),
                    )
                )
            elif rtype == "POWER_NET":
                board.power_nets.append(
                    PowerNetSpec(
                        net=rec["net"],
                        current_a=float(rec["current_a"]),
                        max_dt_c=float(rec.get("max_dt_c", 20.0)),
                    )
                )

    return board


def write_eprj3(board: Eprj3Board, archive_path: Path) -> Path:
    """Serialize an Eprj3Board into a standard ZIP-packaged .eprj3 archive."""
    path = Path(archive_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    proj_meta = {
        "schema": "eprj3-pro-v1",
        "name": board.project_name,
        "stackup": board.stackup_id,
        "board_bbox_mm": list(board.board_bbox_mm),
    }
    records = []
    for t in board.tracks:
        records.append({
            "type": "TRACK", "id": t.id, "net": t.net, "layer": t.layer,
            "x1": t.x1, "y1": t.y1, "x2": t.x2, "y2": t.y2, "width_mm": t.width_mm,
        })
    for v in board.vias:
        records.append({
            "type": "VIA", "id": v.id, "net": v.net, "x": v.x, "y": v.y,
            "drill_mm": v.drill_mm, "outer_mm": v.outer_mm,
        })
    for p in board.pads:
        records.append({
            "type": "PAD", "id": p.id, "net": p.net, "layer": p.layer,
            "x": p.x, "y": p.y, "width_mm": p.width_mm, "height_mm": p.height_mm,
        })
    for s in board.silks:
        records.append({
            "type": "SILK", "id": s.id, "layer": s.layer,
            "x": s.x, "y": s.y, "width_mm": s.width_mm, "height_mm": s.height_mm,
        })
    for dp in board.diff_pairs:
        records.append({
            "type": "DIFF_PAIR", "name": dp.name, "pos_net": dp.pos_net, "neg_net": dp.neg_net,
            "target_z_diff_ohm": dp.target_z_diff_ohm, "spacing_mm": dp.spacing_mm,
            "max_skew_mm": dp.max_skew_mm,
        })
    for pn in board.power_nets:
        records.append({
            "type": "POWER_NET", "net": pn.net, "current_a": pn.current_a, "max_dt_c": pn.max_dt_c,
        })

    jsonl = "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("project.json", json.dumps(proj_meta, ensure_ascii=False, indent=2))
        zf.writestr("PCB/main.epcb", jsonl)
    return path
