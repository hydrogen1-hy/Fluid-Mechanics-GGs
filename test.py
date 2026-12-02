import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
import calc


def close(a, b, tol):
    assert abs(a - b) <= tol, f"{a} != {b} (tol {tol})"


def test_friction_factor():
    close(calc.friction_factor(1e5, 0.0), 0.0180, 4e-4)         # smooth pipe, Moody chart
    close(calc.friction_factor(1e6, 1e-3), 0.0198, 4e-4)        # rough pipe, Moody chart
    close(calc.friction_factor(1000, 0.01), 0.064, 1e-12)       # laminar: 64/Re
    assert calc.friction_factor(0, 0.001) == 0.0


def test_diameters():
    d = calc.make_design(2.0)
    close(d["Dm"], math.sqrt(4 * 0.150 / (math.pi * 2.0)), 1e-12)
    close(d["Db"], math.sqrt(4 * 0.075 / (math.pi * 2.0)), 1e-12)
    close(d["Ds"], math.sqrt(4 * 0.050 / (math.pi * 1.5)), 1e-12)


def test_segments_and_branch_flow():
    d = calc.make_design(2.0)
    rows = calc.discharge_losses(d, 150)[0]
    assert len(rows) == 13
    close(rows[0]["L"], math.hypot(10, 5), 1e-12)               # 0->1: dx 10, dz 5
    close(rows[10]["L"], 5.0, 1e-12)                            # 10->11: dx 3, dz 4
    close(rows[0]["V"], 2.0, 1e-9)                              # main pipe at the design velocity
    close(rows[11]["V"], 2.0, 1e-9)                             # each branch: half the flow, same velocity
    close(rows[12]["K"], 6 * 0.39 + 2 * 0.1, 1e-12)             # Table 2 at location 13
    close(calc.SUCTION_K, 1.38, 1e-12)


def test_pump_curve_interpolation():
    close(calc.pump_head(0), 100, 1e-12)
    close(calc.pump_head(55), 41.5, 1e-12)                      # halfway between (50, 52) and (60, 31)
    close(calc.pump_head(75), 0, 1e-12)
    close(calc.pump_head(90), 0, 1e-12)


def test_operating_points_lie_on_both_curves():
    for v in calc.VELOCITIES:
        a = calc.analyse(v)
        flows = []
        for n in (1, 2, 3):
            Q, H = a["ops"][n]
            close(calc.system_head(a["d"], Q, n), calc.pump_head(Q / n), 1e-6)    # on the system curve ...
            close(H, calc.pump_head(Q / n), 1e-9)                                  # ... and on the pump curve
            flows.append(Q)
        assert flows[0] < flows[1] < flows[2]
        assert flows[1] < 2 * flows[0] and flows[2] < 3 * flows[0]                # parallel pumps: less than n times


def test_energy_balance_closes():
    for v in calc.VELOCITIES:
        close(calc.grade_lines(calc.analyse(v))[1], 0.0, 1e-9)


def test_pipe_cost_by_hand():
    pts = [(0, 632), (10, 637), (13, 638), (15, 639), (19, 640), (22, 641), (26, 642), (32, 643),
           (35, 644), (39, 645), (42, 646), (45, 650), (55, 651), (67, 658)]
    L = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:])]
    d = calc.make_design(2.0)
    Dm, Db, Ds = d["Dm"], d["Db"], d["Ds"]
    main = 250 * Dm ** 2 * (L[0] + L[10]) + 300 * Dm ** 2 * sum(L[1:10])      # HDPE at the ends, steel in the middle
    branches = 2 * 250 * Db ** 2 * (L[11] + L[12])
    suction = 3 * 250 * Ds ** 2 * 5
    cost = calc.pipe_cost(d)
    close(cost["main"], main, 1e-9)
    close(cost["branches"], branches, 1e-9)
    close(cost["suction"], suction, 1e-9)


def test_total_cost_by_hand():
    a = calc.analyse(2.0)
    kw = 998.2 * 9.81 * (a["Qa"] / 1000) * a["Ha"] / 0.608 / 1000
    hours = 805000 / (a["Qa"] / 1000 * 3600)
    annual = kw * hours * 0.0288
    close(a["annual"], annual, 1e-6)
    hp = (998.2 * 9.81 * (a["Qp"] / 3 / 1000) * a["Hp"] / 0.608 / 1000) / 0.7457
    close(a["pump_each"], 1000 * math.sqrt(hp), 1e-6)
    close(a["total"], a["pipes"]["total"] + 3 * a["pump_each"] + 20 * annual, 1e-6)
    best, results = calc.best_design()
    assert all(r["feasible"] for r in results)
    assert best["total"] == min(r["total"] for r in results)


def test_npsh_by_hand():
    a = calc.analyse(2.0)
    q = a["Qp"] / 3
    D = math.sqrt(4 * 0.05 / (math.pi * 1.5))
    V = 4 * q / 1000 / (math.pi * D ** 2)
    Re = V * D / 1.004e-6
    f = calc.friction_factor(Re, 0.0000015 / D)
    loss = f * 5 / D * V ** 2 / 19.62 + 1.38 * V ** 2 / 19.62
    close(calc.npsh(a)["npsha"], (101.3 - 2.339) * 1000 / (998.2 * 9.81) - 2.0 - loss, 1e-9)
    assert calc.npsh(a)["margin"] < 0                           # the known problem: pumps must be lowered


def test_every_task_fits_in_one_discord_message():
    for v in (None, 0.1, 0.5, 1.0, 2.0, 3.0, 5.0, 9.9):
        for text in (calc.task1(v), calc.task2(v), calc.task4(v), calc.task5(v)):
            assert isinstance(text, str) and len(text) <= 1900
    for text in (calc.summary(), calc.task1(), calc.task3()):
        assert len(text) <= 1900


def main():
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"  ok   {name}")
        except Exception as e:                                   # noqa
            failed += 1
            print(f"  FAIL {name}: {type(e).__name__}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} tests passed")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
