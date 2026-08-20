"""★シーケンステスト(86回目 / 勝ち筋ループC): LC-ENERGY-DEAD の「脱出連鎖」。

★対象の選定根拠(§3-(1)、registry の count を正とする):
  `experiments/loss_cause_registry.json` の **LC-ENERGY-DEAD = count 49** が
  実測ベースの敗因で**最大**(直近10提出220試合、負け49件/勝ち3件、格差 +22.8pt)。
  ★対面に集中していない(Alakazam 11 / Crustle 7 / Hariyama+MegaLucario 6 / ミラー 6)
  = **構造的な負け筋**であり、単発の事故や proxy の癖ではない。

★機序(registry より、★推測ではない):
  ATTACH 分岐が「Punk Up は非マリィに届かない」を根拠に
  **エネ0 Munkidori への手張りを 32000 で最優先**する(Luca 実測 88% 一致の意図的設計)。
  その結果**アクティブが2〜4ターン連続でエネ0のまま**即死圏に晒され、討ち取られる。

★★このループが検出したもの(既存2ループには原理的に見えない):
  対策関数 `active_needs_energy_to_escape_lethal()` は **s83 で実装されたが、
  s85 以降 _s90/_s92 のどちらでも「定義されているだけで一度も呼ばれていない」**。
  同様に s92 で作られた `safe_retreat_targets()` も**呼び出しゼロ**。
    - 敗因ループ(A): 負けの結末しか見ないので「関数が呼ばれていない」は見えない
    - KPT ループ(B): **reason 文字列が emit されて初めて**分母に載る。
      呼ばれない関数は**提示ゼロですらなく、静的インベントリにも痕跡が出ない**
  → ★**連鎖テストだけが検出できる型**(依頼文 §2 の実例と同型)。

★勝ち筋(= この負け筋の反転):
  エネ0のアクティブ(Impidimp/Morgrem、逃げ1)が次の番に確実に落とされる局面で、
    S1. ATTACH  : 悪エネを**アクティブ**に付ける(= 逃げエネを払える状態にする)
    S2. RETREAT : 退避して、**生き残れる**ベンチ個体と入れ替える
  ★エネを付けても**耐久は1も上がらない**。価値は「**撤退経路が初めて開くこと**」だけ。
  だから S1 単体では意味が無く、**S2 まで通って初めて勝ち筋になる** = 連鎖テストの対象。

★★陰性対照(§4、必須。s85 のユーザー指摘そのもの):
  > 「エネゼロアクティブへの手張りを入れたら、**無駄撤退を誘発しそう**な気もして怖いです」
  ★完全に正しい懸念。**退避先が居ない/退避先も即死する**局面で手張りすると、
  手張り権(1ターン1枚)を捨てて Munkidori の Adrena-Brain を遅らせるだけの**純損**。
  → N1/N2 で「**連鎖が完結しない盤面では従来どおり Munkidori 最優先(32000)に戻る**」
    ことを確認する。★これが無いと s85 で却下された施策の劣化再実装になる。

★算術(§4、必ず書く):
  - Marnie's Morgrem  HP100 / 逃げ1 / 草弱点(実測 all_card_data: id647 hp100 weak1 retreat1)
  - Marnie's Impidimp HP70  / 逃げ1 / 草弱点(id646)
  - Crustle Superb Scissors 120 → ★**草弱点2倍で 240**。HP100 の Morgrem は即死。
  - Grimmsnarl ex HP320 / 逃げ2 → 240 を受けても **320-240=80 残る = 生存**
  ★つまり「Morgrem がアクティブ・GX がベンチ」の局面は、
    **退避すれば助かり、退避しなければ死ぬ**という連鎖テストに最適な形。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "submission_build"))

import decision_requirements as D  # noqa: E402

CRUSTLE = 345
CRUSTLE_HP = 150
GRASS = 1

MORGREM_HP = 100
GX_HP = 320


def build(M, bench="gx"):
    """局面を構築する。

    bench: 退避先の状況を切り替える(★陰性対照のため)
      "gx"     = ベンチに攻撃可能な Grimmsnarl ex(HP320、240を耐える) → **連鎖が完結する**
      "frail"  = ベンチは Impidimp(HP70)のみ → 240 で即死 = **退避しても無意味**(陰性対照)
      "empty"  = ベンチに退避先が居ない(Munkidori のみ・エネ0で壁にもならない)(陰性対照)
    """

    class Mon:
        def __init__(self, cid, e=0, dmg=0, hp=100, etype=None):
            self.id = cid
            self.energies = [etype if etype is not None else M.DARKNESS_ENERGY] * e
            self.maxHp = hp
            self.hp = max(1, hp - dmg)
            self.serial = id(self)

    class Card:
        def __init__(self, cid):
            self.id = cid
            self.cardId = cid

    class PS:
        def __init__(self, active, bench, hand=()):
            self.active = [active] if active else []
            self.bench = list(bench)
            self.hand = list(hand)
            self.handCount = len(hand)
            self.discard = []
            self.prize = [None] * 6
            self.deckCount = 30
            self.deck = []
            self.supporterPlayed = False

    class Cur:
        def __init__(self, me, op):
            self.players = [me, op]
            self.yourIndex = 0
            self.turn = 8
            self.result = -1
            self.stadium = []

    class Obs:
        def __init__(self, me, op):
            self.current = Cur(me, op)
            self.select = None

    class Sel:
        def __init__(self, ctx, opts):
            self.context = ctx
            self.option = opts
            self.minCount = 1
            self.maxCount = 1
            self.deck = []
            self.effect = None

    class Opt:
        def __init__(self, otype, index=0, area=None, **kw):
            self.type = otype
            self.index = index
            self.area = area
            self.playerIndex = None
            self.inPlayArea = None
            self.inPlayIndex = None
            for k, v in kw.items():
                setattr(self, k, v)

    # --- 自分: アクティブは **エネ0 の Morgrem**(= LC-ENERGY-DEAD そのものの形)
    active = Mon(M.MORGREM, e=0, hp=MORGREM_HP)
    # ★Munkidori は常にベンチに居る(実戦の最頻形。Adrena-Brain 運用のため)
    munki = Mon(M.MUNKIDORI, e=0, hp=110)
    if bench == "gx":
        # 攻撃可能(エネ2)・HP320 で 240 を耐える = 退避先として成立する
        others = [Mon(M.GRIMMSNARL_EX, e=2, hp=GX_HP)]
    elif bench == "frail":
        others = [Mon(M.IMPIDIMP, e=1, hp=70)]
    else:  # empty
        others = []
    me = PS(active, others + [munki], [Card(M.DARKNESS_ENERGY)])

    # --- 相手: エネ3付き Crustle(Superb Scissors 120 → 草弱点2倍で 240)
    op = PS(Mon(CRUSTLE, e=3, hp=CRUSTLE_HP, etype=GRASS), [])
    return Obs(me, op), Mon, Sel, Opt, active, munki


def attach_opt(M, Opt, area, idx):
    """手張り(OptionType.ATTACH)の選択肢を、実測どおりのフィールド規約で作る。

    ★in_play_pokemon() は inPlayArea+inPlayIndex を優先して読む(main.py:1365-1368)。
      playerIndex は ATTACH では常に None(暗黙的に自分の場)= 推測ではなく実装準拠。
    """
    return Opt(M.OptionType.ATTACH, index=idx, area=area,
               inPlayArea=area, inPlayIndex=idx)


def munki_index(M, obs):
    """ベンチ配列内の Munkidori の位置(盤面の並び順に依存しないようにする)。

    ★§4「盤面の並び順が変わると壊れる」対策。ID で引き当てる。
    """
    bench = M.my_state(obs).bench or []
    for i, p in enumerate(bench):
        if p is not None and p.id == M.MUNKIDORI:
            return i
    raise AssertionError("Munkidori がベンチに居ない(テスト盤面の構築ミス)")


def pick(M, obs, sel):
    obs.select = sel
    detail = []
    for i, o in enumerate(sel.option):
        try:
            s, why = M.score_option(obs, o)
        except Exception as e:
            s, why = -10 ** 9, f"ERR {type(e).__name__}: {e}"
        detail.append((i, s, why))
    return max(detail, key=lambda x: x[1])[0], detail


def show(label, detail, chosen, expect):
    ok = chosen == expect
    print(f"  [{'PASS' if ok else '**FAIL**'}] {label}")
    ordered = sorted(detail, key=lambda x: -x[1])
    for i, s, why in ordered:
        mark = "<-" if i == chosen else "  "
        star = "*" if i == expect else " "
        print(f"      {mark}{star} idx={i} {s:>8}  {str(why)[:74]}")
    # ★§4「PASS したが正しい理由で PASS していない」対策: 1位と2位の差を必ず出す
    if len(ordered) >= 2:
        gap = ordered[0][1] - ordered[1][1]
        flag = "  ★同点/僅差(順序依存の疑い)" if gap <= 300 else ""
        print(f"          [gap] 1位-2位 = {gap}{flag}")
    return ok


def run(agent):
    print(f"=== {agent} ===")
    M = D.load_agent(agent)
    res = []

    # ---------------- 本命: 連鎖が完結する盤面 ----------------
    obs, Mon, Sel, Opt, active, munki = build(M, bench="gx")
    threat = M.opp_max_attack_damage(obs)
    print(f"    [fact] 相手の打点 = {threat} (Superb Scissors 120 x2 草弱点)")
    print(f"    [fact] アクティブ Morgrem HP{M.remaining_hp(active)} / エネ"
          f"{len(active.energies)} / 逃げ{M.retreat_cost(active)}")
    print(f"    [fact] lethal_next = {threat >= M.remaining_hp(active)} "
          f"(240 >= 100 → このままなら次の番に確実に落ちる)")
    print(f"    [arith] 退避先 Grimmsnarl ex: HP{GX_HP} - {threat} = {GX_HP - threat} "
          f"→ 生存(退避先として成立)")

    # S1: ATTACH の宛先は「エネ0のアクティブ」(撤退経路を開く)
    #     ★対抗馬は Munkidori(32000 = 現行の最優先)
    # ★フィールド規約は推測しない: ATTACH は in_play_pokemon() の (1) の系統
    #   = inPlayArea + inPlayIndex(playerIndex は常に None で暗黙的に自分の場)。
    #   main.py:1345-1375 の docstring で実測確認済み。
    o_active = attach_opt(M, Opt, M.AreaType.ACTIVE, 0)
    o_munki = attach_opt(M, Opt, M.AreaType.BENCH, munki_index(M, obs))
    chosen, detail = pick(M, obs, Sel(M.SelectContext.MAIN, [o_active, o_munki]))
    res.append(show("S1 ATTACH: エネ0アクティブへ手張り(撤退経路を開く)",
                    detail, chosen, 0))

    # S2: RETREAT が実際に成立する(エネを付けた前提で、退避が最善手になる)
    #     ★S1 が通っても S2 が通らなければ勝ち筋は完成しない = 連鎖テストの本体
    obs2, _, Sel2, Opt2, active2, _ = build(M, bench="gx")
    active2.energies = [M.DARKNESS_ENERGY]  # S1 の結果を反映(エネ1 = 逃げ1を払える)
    o_retreat = Opt2(M.OptionType.RETREAT, index=0)
    o_end = Opt2(M.OptionType.END, index=1)
    chosen, detail = pick(M, obs2, Sel2(M.SelectContext.MAIN, [o_retreat, o_end]))
    print(f"    [fact] 手張り後: エネ{len(active2.energies)} >= 逃げ"
          f"{M.retreat_cost(active2)} → 撤退コストを払える")
    res.append(show("S2 RETREAT: 手張り後、確実に落ちる盤面から退避する",
                    detail, chosen, 0))

    # ---------------- 陰性対照 ----------------
    # ★N1: 退避先が居ても即死する(Impidimp HP70 < 240)なら、手張りしてはいけない
    obsN, _, SelN, OptN, _, _ = build(M, bench="frail")
    chosen, detail = pick(M, obsN, SelN(M.SelectContext.MAIN, [
        attach_opt(M, OptN, M.AreaType.ACTIVE, 0),
        attach_opt(M, OptN, M.AreaType.BENCH, munki_index(M, obsN))]))
    res.append(show("N1 [陰性対照] 退避先も即死(Impidimp70<240) → Munkidori 最優先のまま",
                    detail, chosen, 1))

    # ★N2: そもそも退避先が居ない → 従来どおり Munkidori 最優先(手張り権を無駄にしない)
    obsN2, _, SelN2, OptN2, _, _ = build(M, bench="empty")
    chosen, detail = pick(M, obsN2, SelN2(M.SelectContext.MAIN, [
        attach_opt(M, OptN2, M.AreaType.ACTIVE, 0),
        attach_opt(M, OptN2, M.AreaType.BENCH, munki_index(M, obsN2))]))
    res.append(show("N2 [陰性対照] 退避先なし → Munkidori 最優先のまま(純損を出さない)",
                    detail, chosen, 1))

    print(f"  --> {sum(res)}/{len(res)} steps PASS\n")
    return all(res)


def main():
    agents = sys.argv[1:] or ["_s92_acesave"]
    ok = {}
    for a in agents:
        try:
            ok[a] = run(a)
        except Exception:
            import traceback
            traceback.print_exc()
            ok[a] = False
    print("=== summary ===")
    for a, v in ok.items():
        print(f"  {a:>18}: {'ALL PASS' if v else 'FAIL'}")
    return 0 if all(ok.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
