"""Pokémon TCG AI Battle Challenge — 提出エージェント (v3.0: Dragapult ex + Blaziken ex 2アタッカー)

契約: agent(obs_dict) -> list[int]
  - デッキ選択ターン: 60 枚の card ID を返す
  - 通常ターン: obs["select"]["option"] から maxCount 個の index を返す

鉄則: 絶対にクラッシュさせない。何が来ても必ず合法な fallback を返す。

デッキ: Dreepy(119)→Drakloak(120)→Dragapult ex(121) と Torchic(410)→Combusken(411)→
Blaziken ex(326) の2アタッカー構成（実際の環境トップデッキ写真から抽出、2026-07-05）。
どちらか一方が完成した時点でそちらの主力技（Phantom Dive / Smolder-sault）を使い、
両方揃うまで待たない。Blaziken ex の特性 Seething Spirit（トラッシュ→エネ再装着）で
エネ加速。ローカル計測: vs first 33.5%（N=200）、vs random 75.5%（N=200）。

提出構成（ADR-0002）: 単一 main.py（外部 import・probe 不可なので焼き込み）。
実行時は /kaggle_simulations/agent/ に展開される。deck.csv は cwd→/kaggle_simulations/agent/→
__file__ の順で読む。**副作用ゼロ**: 可変グローバル状態を持たない（_DECK_CACHE のみ、対局間で
共有されても安全な read-only キャッシュ）。
"""
from __future__ import annotations

import os
import random

# ハードコード済み 60枚デッキ（deck.csv が読めない/60枚でない時の最終保険）。
_FALLBACK_DECK = [
    119, 119, 119, 119, 120, 120, 120, 120, 121, 121,
    410, 410, 411, 411, 326, 326, 31, 140, 1071, 235,
    112, 343,
    1086, 1086, 1086, 1086, 1152, 1152, 1152, 1152,
    1121, 1121, 1121, 1121, 1079, 1079, 1079, 1097, 1097,
    1080, 1227, 1227, 1227, 1227, 1182, 1182, 1182, 1182,
    1198, 1231,
    2, 2, 2, 2, 2, 5, 5, 5, 5, 5,
]

# ---- enum 定数（ADR-0006, visualizer ラベル突合で確定）----
SEL_MAIN, SEL_CARD, SEL_ENERGY, SEL_SKILL, SEL_COUNT, SEL_YESNO = 0, 1, 4, 5, 8, 9
CTX_SETUP_ACTIVE, CTX_SETUP_BENCH, CTX_SWITCH, CTX_TO_ACTIVE = 1, 2, 3, 4
CTX_TO_HAND, CTX_DISCARD, CTX_ATTACH_TO = 7, 8, 22
CTX_DISCARD_ENERGY, CTX_SKILL_ORDER, CTX_DRAW_COUNT, CTX_IS_FIRST = 30, 34, 38, 41
OPT_NUMBER, OPT_YES, OPT_NO, OPT_CARD, OPT_ENERGY = 0, 1, 2, 3, 6
OPT_PLAY, OPT_ATTACH, OPT_EVOLVE, OPT_ABILITY = 7, 8, 9, 10
OPT_RETREAT, OPT_ATTACK, OPT_END, OPT_SKILL = 12, 13, 14, 15

# デッキ固有のカードID
ID_DREEPY, ID_DRAKLOAK, ID_DRAGAPULT_EX = 119, 120, 121
ID_TORCHIC, ID_COMBUSKEN, ID_BLAZIKEN_EX = 410, 411, 326

# 攻撃ID（official cg エンジンで実データ照合済み）
ATTACK_PHANTOM_DIVE = 154
ATTACK_JET_HEADBUTT = 153
ATTACK_DRAGON_HEADBUTT = 152
ATTACK_SMOLDERSAULT = 453
ATTACK_COMBUSKEN_COMBUSTION = 577
ATTACK_DOUBLE_KICK = 578
ATTACK_TORCHIC_COLLECT = 575
ATTACK_TORCHIC_COMBUSTION = 576
ATTACK_ALLURE = 19

_KNOWN_DAMAGE = {
    ATTACK_PHANTOM_DIVE: 200,
    ATTACK_JET_HEADBUTT: 70,
    ATTACK_DRAGON_HEADBUTT: 70,
    ATTACK_SMOLDERSAULT: 200,
    ATTACK_COMBUSKEN_COMBUSTION: 20,
    ATTACK_DOUBLE_KICK: 40,
    ATTACK_TORCHIC_COLLECT: 0,
    ATTACK_TORCHIC_COMBUSTION: 10,
    ATTACK_ALLURE: 0,
}
_DRAWBACK_ATTACKS = {ATTACK_SMOLDERSAULT}
_PRIORITY_ATTACKS = {ATTACK_PHANTOM_DIVE}

FIRST_CHOICE_YES = True
_TURN_ACTION_CAP = 60

_DECK_CACHE = None


def _deck_path():
    """公式サンプルと同じ解決順: まず cwd の deck.csv、無ければ
    /kaggle_simulations/agent/deck.csv、それも無ければ __file__ 基準。"""
    for p in ("deck.csv",
              "/kaggle_simulations/agent/deck.csv",
              os.path.join(os.path.dirname(os.path.abspath(__file__)), "deck.csv")):
        if os.path.exists(p):
            return p
    return "deck.csv"


def _load_deck():
    global _DECK_CACHE
    if _DECK_CACHE is not None:
        return _DECK_CACHE
    deck = []
    try:
        with open(_deck_path(), encoding="utf-8") as f:
            for line in f:
                s = line.strip()
                if s and not s.startswith("#"):
                    tok = s.split(",")[0].strip()
                    if tok.isdigit():
                        deck.append(int(tok))
    except Exception:
        deck = []
    if len(deck) != 60:
        deck = list(_FALLBACK_DECK)
    _DECK_CACHE = deck
    return deck


def _opt_type(o):
    return o.get("type") if isinstance(o, dict) else o


def _my_side(cur):
    try:
        me = cur.get("yourIndex", 0)
        return (cur.get("players") or [])[me]
    except Exception:
        return {}


def _opp_side(cur):
    try:
        me = cur.get("yourIndex", 0)
        players = cur.get("players") or []
        return players[1 - me] if len(players) > 1 else {}
    except Exception:
        return {}


def _count_id_in_zone(side, zone, card_id):
    n = 0
    for m in (side.get(zone) or []):
        if isinstance(m, dict) and m.get("id") == card_id:
            n += 1
    return n


def _in_play(cur, card_id):
    me = _my_side(cur)
    return (_count_id_in_zone(me, "active", card_id)
            + _count_id_in_zone(me, "bench", card_id)) > 0


def _dragapult_line_ready(cur):
    return _in_play(cur, ID_DRAGAPULT_EX)


def _blaziken_line_ready(cur):
    return _in_play(cur, ID_BLAZIKEN_EX)


def _dragapult_line_progress(cur):
    if _in_play(cur, ID_DRAGAPULT_EX):
        return 2
    if _in_play(cur, ID_DRAKLOAK) or _in_play(cur, ID_DREEPY):
        return 1
    return 0


def _blaziken_line_progress(cur):
    if _in_play(cur, ID_BLAZIKEN_EX):
        return 2
    if _in_play(cur, ID_COMBUSKEN) or _in_play(cur, ID_TORCHIC):
        return 1
    return 0


def _opp_bench_has_damage(cur):
    opp = _opp_side(cur)
    for m in (opp.get("bench") or []):
        if isinstance(m, dict):
            hp, maxhp = m.get("hp"), m.get("maxHp")
            if hp is not None and maxhp is not None and hp < maxhp:
                return True
    return False


def _opp_active_hp(cur):
    opp = _opp_side(cur)
    oa = (opp.get("active") or [None])[0]
    if isinstance(oa, dict):
        return oa.get("hp"), oa.get("serial")
    return None, None


def _hand_card_id(cur, hand_index):
    try:
        me = cur.get("yourIndex", 0)
        hand = (cur.get("players") or [])[me].get("hand") or []
        if 0 <= hand_index < len(hand):
            return hand[hand_index].get("id")
    except Exception:
        pass
    return None


def _choose_attack(atk_opts, cur):
    opp_hp, _ = _opp_active_hp(cur)

    priority = [(i, o) for i, o in atk_opts if o.get("attackId") in _PRIORITY_ATTACKS]
    if priority:
        return [priority[0][0]]

    scored = []
    for i, o in atk_opts:
        aid = o.get("attackId")
        dmg = _KNOWN_DAMAGE.get(aid, o.get("damage") or 0)
        ko = opp_hp is not None and dmg >= opp_hp > 0
        drawback = aid in _DRAWBACK_ATTACKS
        scored.append((ko, dmg, drawback, i))

    ko_opts = [s for s in scored if s[0]]
    if ko_opts:
        best = min(ko_opts, key=lambda s: s[1])
        return [best[3]]

    no_drawback = [s for s in scored if not s[2]]
    pool = no_drawback if no_drawback else scored
    best = max(pool, key=lambda s: s[1])
    return [best[3]]


def _choose_evolve_index(evolve_opts, cur):
    dragapult_p = _dragapult_line_progress(cur)
    blaziken_p = _blaziken_line_progress(cur)

    candidates = []
    for i, o in evolve_opts:
        hand_idx = o.get("index") if isinstance(o, dict) else None
        target_cid = _hand_card_id(cur, hand_idx) if hand_idx is not None else None
        candidates.append((i, target_cid))

    dragapult_cids = (ID_DRAKLOAK, ID_DRAGAPULT_EX)
    blaziken_cids = (ID_COMBUSKEN, ID_BLAZIKEN_EX)

    lines = sorted(
        [(dragapult_p, dragapult_cids), (blaziken_p, blaziken_cids)],
        key=lambda x: x[0],
    )
    for progress, cids in lines:
        if progress >= 2:
            continue
        for i, cid in candidates:
            if cid in cids:
                return i

    return candidates[0][0] if candidates else None


def _choose_ability(ability_opts, cur):
    for i, o in ability_opts:
        name = (o.get("name") or "") if isinstance(o, dict) else ""
        if "Seething Spirit" in name:
            return [i]
    return [ability_opts[0][0]]


def _choose_main(opts, cur):
    action_count = cur.get("turnActionCount") or 0 if isinstance(cur, dict) else 0
    by_type = {}
    for i, o in enumerate(opts):
        by_type.setdefault(_opt_type(o), []).append((i, o))

    if action_count >= _TURN_ACTION_CAP and OPT_END in by_type:
        return [by_type[OPT_END][0][0]]

    dragapult_ready = _dragapult_line_ready(cur)
    blaziken_ready = _blaziken_line_ready(cur)

    if (dragapult_ready or blaziken_ready) and OPT_ATTACK in by_type:
        main_attack_ids = {ATTACK_PHANTOM_DIVE, ATTACK_SMOLDERSAULT}
        main_attack_opts = [(i, o) for i, o in by_type[OPT_ATTACK] if o.get("attackId") in main_attack_ids]
        if main_attack_opts:
            return _choose_attack(main_attack_opts, cur)
        opp_hp, _ = _opp_active_hp(cur)
        if opp_hp is not None and opp_hp > 0:
            for i, o in by_type[OPT_ATTACK]:
                dmg = _KNOWN_DAMAGE.get(o.get("attackId"), o.get("damage") or 0)
                if dmg >= opp_hp:
                    return _choose_attack(by_type[OPT_ATTACK], cur)

    if _opp_bench_has_damage(cur) and OPT_ABILITY in by_type:
        return _choose_ability(by_type[OPT_ABILITY], cur)

    if OPT_EVOLVE in by_type:
        evolve_i = _choose_evolve_index(by_type[OPT_EVOLVE], cur)
        if evolve_i is not None:
            return [evolve_i]
    if OPT_PLAY in by_type:
        return [by_type[OPT_PLAY][0][0]]
    if OPT_ATTACH in by_type:
        return [by_type[OPT_ATTACH][0][0]]
    if OPT_ABILITY in by_type:
        return _choose_ability(by_type[OPT_ABILITY], cur)
    if OPT_ATTACK in by_type:
        return _choose_attack(by_type[OPT_ATTACK], cur)
    if OPT_END in by_type:
        return [by_type[OPT_END][0][0]]
    return [0]


def _choose_setup_active(sel, cur):
    opts = sel.get("option") or []
    if not opts:
        return []
    for i, o in enumerate(opts):
        cid = _hand_card_id(cur, o.get("index")) if isinstance(o, dict) else None
        if cid in (ID_DREEPY, ID_TORCHIC):
            return [i]
    return [0]


def _choose_card(sel, cur):
    opts = sel.get("option") or []
    ctx = sel.get("context")
    mx = sel.get("maxCount", 1) or 1
    mn = sel.get("minCount", 0) or 0
    n = len(opts)
    if n == 0:
        return []

    if ctx == CTX_SETUP_ACTIVE:
        return _choose_setup_active(sel, cur)
    if ctx == CTX_SETUP_BENCH:
        return list(range(min(mx, n)))
    if ctx in (CTX_TO_HAND, CTX_ATTACH_TO):
        return list(range(min(max(mn, 1), n)))
    if ctx == CTX_DISCARD:
        k = min(max(mn, mx), n)
        me = cur.get("yourIndex", 0)
        hand = (cur.get("players") or [{}])[me].get("hand") or []
        energy_ids = {2, 5}
        energy_first = sorted(
            range(n),
            key=lambda i: 0 if (isinstance(opts[i], dict)
                                 and 0 <= (opts[i].get("index") or -1) < len(hand)
                                 and hand[opts[i]["index"]].get("id") in energy_ids) else 1,
        )
        return sorted(energy_first[:k])
    if ctx == CTX_TO_ACTIVE:
        return [0]
    k = min(max(mn, 1), mx, n)
    return list(range(k))


def agent(obs):
    try:
        sel = obs.get("select")
        if sel is None:
            return _load_deck()
        opts = sel.get("option") or []
        if not opts:
            return []
        cur = obs.get("current") or {}

        t = sel.get("type")
        mx = sel.get("maxCount", 1) or 1
        mn = sel.get("minCount", 0) or 0
        n = len(opts)

        if t == SEL_MAIN:
            return _choose_main(opts, cur)
        if t == SEL_CARD:
            return _choose_card(sel, cur)
        if t == SEL_YESNO:
            want = OPT_YES if FIRST_CHOICE_YES else OPT_NO
            for i, o in enumerate(opts):
                if _opt_type(o) == want:
                    return [i]
            return [0]
        if t == SEL_ENERGY:
            return list(range(min(max(mn, 1), mx, n)))
        if t == SEL_COUNT:
            return [n - 1]
        if t == SEL_SKILL:
            return list(range(min(max(mn, mx), n)))
        return list(range(min(max(mn, 1), mx, n)))
    except Exception:
        try:
            sel = obs.get("select") or {}
            opts = sel.get("option") or []
            n = len(opts)
            mx = sel.get("maxCount", 1) or 1
            if n == 60 and sel is None:
                pass
            a = random.sample(range(n), min(mx, n)) if n else []
            return a
        except Exception:
            return []
