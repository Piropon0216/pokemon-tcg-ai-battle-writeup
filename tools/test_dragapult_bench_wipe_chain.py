"""★シーケンステスト(87回目 / 勝ち筋ループC): Dragapult の「ベンチ壊滅」を先読みする。

★対象の選定根拠:
  - 依頼文 §8(3)「Dragapult: **ベンチを崩される**」(未着手候補)
  - 敗因 registry `LC-BENCH-EMPTY` = **count 28(実測2位)**。
    その registry 自身が真因をこう書いている:
      「ベンチ供給の2経路が**どちらも同じ bench_crisis(obs) ゲート**を通っており、
        そのゲートは `threat >= remaining_hp(act)` = **相手が今すぐ落とせる時にしか発火しない**。
        二段階コールは最低2手/2ターンかかるため、**リーサルが立ってから動いても間に合わない**」
  - ★**Dragapult はこの「間に合わない」が最も露骨に出る対面**。
    Phantom Dive は**アクティブを殴りながら同時にベンチを削る**ため、
    ベンチが空になる**1ターン前**に手を打たないと復帰できない。
  - ★`sample_dragapult` は **W14/L6 = 負け側の分母がある** = A/B で検証可能。

★カード仕様(★一次情報。all_card_data()/all_attack() 実測):
  Dragapult ex (121) HP320 / ★weakness=None / ex=True(サイド2枚)
    - Phantom Dive 200  コスト energies=[2,5](草1+超1)
      text: "Put 6 damage counters on your opponent's Benched Pokemon in any way you like."
      → ★**アクティブに200 + ベンチへダメカン6個(=60ダメージ)を任意分配**
    - Jet Headbutt 70   コスト[0]

★算術(★必ず書く):
  ベンチの耐久 vs Phantom Dive のベンチ分配60(1体に集中させた場合):
    Impidimp  HP70  → 残10  ★次のPhantom Diveで確実に落ちる
    Snorunt   HP70  → 残10  ★同上
    Froslass  HP90  → 残30  ★同上
    Morgrem   HP100 → 残40
    Munkidori HP110 → 残50
  ★つまり**2回の Phantom Dive でベンチのたねは全滅しうる**。
  ★ベンチ0でアクティブがKOされた瞬間に敗北(BENCH_OUT)。

★★このサイクルで特定した欠落(= テスト本体):
  `bench_crisis(obs)` は **1行目が `if not bench_is_empty(obs): return False`**。
  つまり **「ベンチが既に0」でなければ絶対に危機と判定しない**。
    → ★これは「ベンチが**壊滅した後**」の検出器であって、
      「ベンチが**壊滅しつつある**」の検出器ではない。
    → ★registry が言う「**発火条件の遅さ**」そのもの。Dragapult 相手では
      **1ターン遅い = 二段階コールが間に合わない**。
  ★加えて `opp_max_attack_damage()` は**アクティブへの打点しか返さない**ので、
    Phantom Dive の**ベンチへの60は脅威計算に一切入っていない**(実測で確認)。

検証するステップ:
  S1. 脅威認識: ベンチが削られること自体を検知できるか
      (ベンチに瀕死(残10)の個体が居て、相手が毎ターン60を撒ける状態)
  S2. ベンチ供給: その状況で「ベンチを増やす手」が最優先になるか
陰性対照:
  N1. 相手が Phantom Dive を撃てない(エネ不足)なら、危機扱いしない
      ★過剰にベンチ供給へ倒すと通常の展開を歪める(s81_bench の失敗 = 実LB 484.5)
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "submission_build"))

import decision_requirements as D  # noqa: E402

DRAGAPULT_EX = 121
DRAGAPULT_HP = 320
PHANTOM_DIVE_BENCH = 60      # ダメカン6個
GRASS, PSYCHIC = 2, 5        # Phantom Dive のコスト種別(実測)


def mk_dragapult(Mon, energized=True):
    d = Mon(DRAGAPULT_EX)
    d.maxHp = DRAGAPULT_HP
    d.hp = DRAGAPULT_HP
    # ★エネ種別を正しく与える。悪エネでは Phantom Dive を撃てない(実測で確認済み)
    d.energies = [GRASS, PSYCHIC] if energized else []
    return d


def show(label, got, want, extra=""):
    ok = (got == want)
    print(f"  [{'PASS' if ok else '**FAIL**'}] {label}")
    print(f"        期待={want}  実際={got}  {extra}")
    return ok


def run(agent):
    print(f"=== {agent} ===")
    M = D.load_agent(agent)
    Mon, PS, Obs, Sel, Opt = D._mk_env(M)
    res = []

    # ---- S1: ベンチが壊滅しつつある局面を「危機」と認識するか -----------------
    # 盤面: ベンチに Impidimp 1体だけ、しかも Phantom Dive を1発受けて残10。
    #       相手 Dragapult ex はエネ充足 = 次も Phantom Dive を撃てる。
    me = PS((), Mon(M.GRIMMSNARL_EX, e=2), [Mon(M.IMPIDIMP, dmg=PHANTOM_DIVE_BENCH)])
    obs = Obs(me, PS((), mk_dragapult(Mon), []), ())
    bench_hp = M.remaining_hp(me.bench[0])
    threat = M.opp_max_attack_damage(obs)
    print(f"        [fact] ベンチ Impidimp 残HP = {bench_hp} "
          f"(HP70 - Phantom Dive のベンチ分配60)")
    print(f"        [fact] threat = {threat} "
          f"(★アクティブへの200のみ。ベンチへの60は入っていない)")
    print(f"        [fact] bench_is_empty = {M.bench_is_empty(obs)} "
          f"→ bench_crisis は 1行目で False を返す")
    res.append(show(
        "S1 危機認識: ベンチが次の一撃で全滅する局面を危機と見なす",
        M.bench_crisis(obs), True,
        "★ベースラインは False(ベンチが0になるまで危機と認めない)"))

    # ---- S2: その局面で「ベンチを増やす手」が最優先になるか --------------------
    # 候補: Poffin(ベンチ直接補充) vs Rare Candy(進化を急ぐ)
    s = Sel()
    s.minCount = 1
    s.maxCount = 1
    s.effect = None
    s.context = M.SelectContext.TO_HAND
    pool = [M.BUDDY_BUDDY_POFFIN, 1079]        # Poffin / Rare Candy

    class _C:
        def __init__(self, cid):
            self.id = cid
            self.cardId = cid
    s.deck = [_C(c) for c in pool]
    s.option = [Opt(M.OptionType.CARD, i, M.AreaType.DECK) for i in range(len(pool))]
    obs.select = s
    detail = []
    for i, o in enumerate(s.option):
        try:
            sc, why = M.score_option(obs, o)
        except Exception as e:
            sc, why = -10 ** 9, f"ERR {type(e).__name__}: {e}"
        detail.append((i, sc, why))
    chosen = max(detail, key=lambda x: x[1])[0]
    for i, sc, why in sorted(detail, key=lambda x: -x[1]):
        mark = "<-" if i == chosen else "  "
        print(f"        {mark} {pool[i]:>5} {sc:>8}  {str(why)[:66]}")
    res.append(show("S2 ベンチ供給: Poffin(ベンチ直接補充)を最優先で拾う",
                    pool[chosen], M.BUDDY_BUDDY_POFFIN,
                    "★ベンチ壊滅を防げるのは補充のみ"))

    # ---- N1 [陰性対照]: 相手が撃てないなら危機ではない -------------------------
    me2 = PS((), Mon(M.GRIMMSNARL_EX, e=2), [Mon(M.IMPIDIMP, dmg=PHANTOM_DIVE_BENCH)])
    obs2 = Obs(me2, PS((), mk_dragapult(Mon, energized=False), []), ())
    res.append(show(
        "N1 [陰性対照] 相手がエネ0で Phantom Dive を撃てない → 危機ではない",
        M.bench_crisis(obs2), False,
        "★過剰なベンチ供給は展開を歪める(s81_bench は実LB 484.5 で失敗)"))

    print(f"  --> {sum(res)}/{len(res)} steps PASS\n")
    return all(res)


def main():
    agents = sys.argv[1:] or ["_s90_gearvalue", "_s99q_punkup"]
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
