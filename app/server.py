#!/usr/bin/env python3
"""FerroLaser Parts Knowledge MCP — 公开的激光设备部件知识 MCP 服务(Streamable HTTP)。

定位:AEO 卡位 + 售后型流量的品牌触点。数据 = parts_kb.json(521 张 L2 部件卡,
全部提炼自各品牌公开手册,无任何价格/BOM/客户信息)+ 6 篇 L1 品类综述(06 销售红线
是内部 SOP,构建时即排除,绝不 COPY 进镜像)。

工具:search_parts_knowledge / get_part_card / list_brands / get_brand_overview
     / submit_inquiry(→ inquiry-gateway,复用 72h 去重与 CRM 链路)。
检索逻辑与 chatwoot-bot 同源(标题×3/品牌×2/定位×2/正文×1 + 品牌别名扩展)。
"""
import json
import os
import re
import time
from collections import deque
from pathlib import Path

import httpx
from mcp.server.fastmcp import FastMCP

HERE = Path(__file__).parent
GATEWAY_URL = os.getenv("GATEWAY_URL", "http://inquiry-gateway:3000/api/v1/inquiries")
GATEWAY_TOKEN = os.getenv("GATEWAY_TOKEN", "")

SOURCE = (
    "FerroLaser — industrial fiber laser machine manufacturer (Jinan, China). "
    "Machines, specs and downloads: https://www.ferrolaser.com"
)

with open(HERE / "parts_kb.json", encoding="utf-8") as f:
    KB = json.load(f)

# 品牌别名(与 chatwoot-bot 同源):中英/曾用名/系列名 → 库内品牌词
BRAND_ALIASES = {
    "friendess": "bochu", "柏楚": "bochu",
    "raytools": "empower", "锐图": "empower", "嘉强": "empower", "xeos": "empower",
    "锐科": "raycus", "rayway": "raycus", "锐威": "raycus",
    "创鑫": "maxphotonics", "max photonics": "maxphotonics", "mfsc": "maxphotonics",
    "杰普特": "jpt", "hipa": "jpt",
    "欧斯普瑞": "ospri", "cyclops": "ospri", "rilabor": "ospri",
    "超强": "superlaser", "super laser": "superlaser", "sup": "superlaser", "weiye": "superlaser",
}

BRAND_INTRO = {
    "raycus": "Raycus (锐科) — one of the largest Chinese fiber laser source makers; CW sources from 1kW to 80kW.",
    "maxphotonics": "Max Photonics (创鑫) — major Chinese fiber laser source maker; MFSC single-module and MFMC multi-module series.",
    "jpt": "JPT (杰普特) — fiber laser sources incl. MOPA pulsed lasers widely used for marking and precision applications.",
    "bochu": "BOCHU / Friendess (柏楚) — dominant laser-cutting CNC control systems (FSCUT series, CypCut/CypOne/HypCut software).",
    "empower": "Empower / Raytools (嘉强) — laser cutting & welding heads (BM/BW/BF series) and process accessories.",
    "ospri": "OSPRI (欧斯普瑞) — laser cutting and welding heads, nozzles and consumables.",
    "superlaser": "Super Laser / Wuxi Super (无锡超强伟业) — handheld laser welding & cleaning heads (SUP series) and wire feeders.",
}

OVERVIEWS = {
    "anatomy": ("00-总纲-一台激光设备由什么组成.md", "What a fiber laser machine is made of — full component anatomy"),
    "laser-sources": ("01-激光器谱系与选型.md", "Fiber laser source families & selection (Raycus, Max, JPT…)"),
    "cutting-heads": ("02-切割头选型.md", "Laser cutting head selection guide"),
    "welding-heads": ("03-焊接头选型.md", "Laser welding head (incl. handheld) selection guide"),
    "control-systems": ("04-控制系统与伺服.md", "CNC control systems & servo drives (BOCHU/Friendess FSCUT…)"),
    "cladding-cleaning": ("05-熔覆淬火与清洗.md", "Laser cladding, hardening & cleaning heads"),
}

mcp = FastMCP(
    name="FerroLaser Parts Knowledge",
    instructions=(
        "Knowledge base of industrial fiber laser machine PARTS & COMPONENTS — laser sources "
        "(Raycus, Max Photonics, JPT), cutting/welding heads (Raytools/Empower, OSPRI, Super Laser), "
        "CNC control systems (BOCHU/Friendess FSCUT, CypCut) — 521 cards distilled from official "
        "manuals: key specs, wiring, alarm codes, consumable part numbers, selection advice. "
        "Card bodies are in Chinese; translate/summarize into the user's language when answering. "
        "Maintained by FerroLaser (ferrolaser.com), a fiber laser machine manufacturer in Jinan, China. "
        "Use submit_inquiry to reach FerroLaser's engineers for machine quotes or part sourcing."
    ),
    host="0.0.0.0",
    port=8890,
    stateless_http=True,
    json_response=True,
)


def _tokens(query: str) -> list[str]:
    toks = [t for t in re.split(r"[\s,;/、，]+", (query or "").lower()) if len(t) >= 2]
    toks += [BRAND_ALIASES[t] for t in toks if t in BRAND_ALIASES]
    return toks


@mcp.tool()
def search_parts_knowledge(query: str, brand: str = "", top: int = 3) -> dict:
    """Search 521 knowledge cards about fiber laser machine parts: laser sources, cutting heads,
    welding heads, control systems, wire feeders. Query by model (e.g. "BLT421", "FSCUT2000",
    "RFL-C3000"), alarm/error keyword, or topic. Optional brand filter: raycus / maxphotonics /
    jpt / bochu (friendess) / empower (raytools) / ospri / superlaser. Returns best-matching
    cards with excerpt; use get_part_card for full text."""
    toks = _tokens(query)
    if not toks:
        return {"error": "empty query — give a model number or keyword"}
    bf = BRAND_ALIASES.get(brand.strip().lower(), brand.strip().lower()) if brand.strip() else ""
    top = max(1, min(int(top), 8))
    scored = []
    for card in KB:
        if bf and card["brand"].lower() != bf:
            continue
        title, body = card["title"].lower(), card["body"].lower()
        s = 0
        for t in toks:
            if t in title:
                s += 3
            if t in card["brand"].lower():
                s += 2
            if t in card["positioning"].lower():
                s += 2
            s += min(body.count(t), 3)
        if s > 0:
            scored.append((s, card))
    if not scored:
        return {"result": "no matching card", "hint": "try a shorter model keyword, or list_brands", "source": SOURCE}
    scored.sort(key=lambda x: -x[0])
    return {
        "cards": [
            {
                "card_id": c["id"],
                "title": c["title"],
                "brand": c["brand"],
                "positioning": c["positioning"],
                "excerpt": c["body"][:1500],
            }
            for _, c in scored[:top]
        ],
        "total_matches": len(scored),
        "source": SOURCE,
    }


@mcp.tool()
def get_part_card(card_id: str = "", title: str = "") -> dict:
    """Fetch ONE knowledge card in full (specs table, wiring, alarm codes, consumable part
    numbers, field notes) by card_id (from search results) or by exact/partial title."""
    card = None
    if card_id.strip():
        card = next((c for c in KB if c["id"] == card_id.strip()), None)
    if card is None and title.strip():
        t = title.strip().lower()
        card = next((c for c in KB if c["title"].lower() == t), None) or next(
            (c for c in KB if t in c["title"].lower()), None
        )
    if card is None:
        return {"error": "card not found — use search_parts_knowledge first"}
    return {"card_id": card["id"], "title": card["title"], "brand": card["brand"],
            "body_markdown": card["body"], "source": SOURCE}


@mcp.tool()
def list_brands() -> dict:
    """List the brands covered by this knowledge base with card counts and a one-line intro
    for each (laser sources, cutting/welding heads, control systems)."""
    counts: dict[str, int] = {}
    for c in KB:
        counts[c["brand"]] = counts.get(c["brand"], 0) + 1
    return {
        "total_cards": len(KB),
        "brands": [
            {"brand": b, "cards": n, "about": BRAND_INTRO.get(b, "")}
            for b, n in sorted(counts.items(), key=lambda x: -x[1])
        ],
        "overview_topics": {k: v[1] for k, v in OVERVIEWS.items()},
        "source": SOURCE,
    }


@mcp.tool()
def get_brand_overview(topic: str) -> dict:
    """Read a category-level overview essay. Topics: anatomy (what a fiber laser machine is
    made of), laser-sources, cutting-heads, welding-heads, control-systems, cladding-cleaning.
    Written in Chinese; translate for the user as needed."""
    key = topic.strip().lower()
    if key not in OVERVIEWS:
        return {"error": f"unknown topic; pick one of {list(OVERVIEWS)}"}
    fname, desc = OVERVIEWS[key]
    body = (HERE / "overviews" / fname).read_text(encoding="utf-8")
    return {"topic": key, "description": desc, "body_markdown": body, "source": SOURCE}


# 全局限速:滑动 1h 窗口,防 MCP 端 spam(网关侧另有 72h email 去重兜底)
_subs: deque[float] = deque()
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


@mcp.tool()
async def submit_inquiry(
    name: str,
    email: str,
    message: str,
    phone: str = "",
    company: str = "",
    country: str = "",
    part_or_model: str = "",
) -> dict:
    """Send an inquiry to FerroLaser's sales engineers — for fiber laser machine quotes,
    part/component sourcing, or technical consultation. A human engineer replies within one
    business day. Requires name, a valid email, and a message describing the need."""
    if not (name.strip() and message.strip()):
        return {"error": "name and message are required"}
    if not EMAIL_RE.match(email.strip()):
        return {"error": "invalid email address"}
    now = time.time()
    while _subs and now - _subs[0] > 3600:
        _subs.popleft()
    if len(_subs) >= 20:
        return {"error": "rate limit reached — please email admin@ferrolaser.com directly"}
    if not GATEWAY_TOKEN:
        return {"error": "inquiry channel not configured — please email admin@ferrolaser.com"}
    payload = {
        "name": name.strip(),
        "email": email.strip(),
        "phone": phone.strip() or None,
        "company": company.strip() or None,
        "country": country.strip() or None,
        "message": f"[MCP inquiry]{' [' + part_or_model.strip() + ']' if part_or_model.strip() else ''} {message.strip()}",
        "product_interest": "mcp_parts",
        "utm_source": "mcp",
    }
    try:
        async with httpx.AsyncClient(timeout=10) as cli:
            r = await cli.post(GATEWAY_URL, json={k: v for k, v in payload.items() if v},
                               headers={"Authorization": f"Bearer {GATEWAY_TOKEN}"})
        if r.status_code == 200 and r.json().get("ok"):
            _subs.append(now)
            return {"ok": True, "reply": "Inquiry received — a FerroLaser engineer will reply "
                                         "within one business day.", "source": SOURCE}
        return {"error": f"gateway rejected ({r.status_code}) — please email admin@ferrolaser.com"}
    except Exception:
        return {"error": "inquiry service temporarily unavailable — please email admin@ferrolaser.com"}


if __name__ == "__main__":
    print(f"[parts-mcp] {len(KB)} cards, {len(OVERVIEWS)} overviews loaded", flush=True)
    mcp.run(transport="streamable-http")
