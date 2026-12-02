#unfortunately these constants are hard-coded. therefore we have to edit the numbers below directly to change them. 

import math
import sys

#Constants, inputs, etc. 
G = 9.81                    # m/s^2
RHO = 998.2                 # kg/m^3   water at 20 C
NU = 1.004e-6               # m^2/s    kinematic viscosity of water at 20 C
P_ATM_KPA = 101.3           # kPa
P_VAP_KPA = 2.339           # kPa      water at 20 C
RIVER_LEVEL = 630.0         # m   minimum river level (worst case)
PUMP_Z = 632.0              # m   pump centreline
CLARIFIER_Z = 658.0         # m   clarifier outlet (location 13)
EPS_HDPE_MM = 0.0015        # mm  absolute roughness (ASSUMED: blank in the brief)
EPS_CS_MM = 0.045           # mm  carbon steel
ETA = 0.608                 # pump efficiency (constant)
NPSHR = 8.0                 # m   NPSH required by the pump
NPSH_MARGIN = 1.0           # m   extra margin we would like above NPSHR
PRICE = 0.0288              # dollars/kWh
ANNUAL_M3 = 805000.0        # m^3 of water pumped per year
YEARS = 20.0                # economic life (no discounting)
Q_AVG = 50.0                # L/s average flow
Q_PEAK = 150.0              # L/s peak flow
V_SUCTION = 1.5             # m/s in each suction line at the average flow


# Project data 

N_PUMPS = 3
VELOCITIES = [0.5, 1.0, 2.0, 3.0, 5.0]       # the five candidate design velocities (m/s)
HP_PER_KW = 1.0 / 0.7457

# Table 3: one pump, (flow L/s, head m)
PUMP_CURVE = [(0, 100), (10, 98), (20, 96), (30, 85), (40, 69),
              (50, 52), (60, 31), (65, 20), (70, 8), (75, 0)]

# Table 1: (x, z) in metres of locations 0 to 13 (0 = pump discharge, 13 = clarifier outlet)
NODES = [(0, 632), (10, 637), (13, 638), (15, 639), (19, 640), (22, 641),
         (26, 642), (32, 643), (35, 644), (39, 645), (42, 646),
         (45, 650), (55, 651), (67, 658)]

# Material of the 13 segments (segment i runs from location i to i+1): HDPE or CS (carbon steel).
# Segments 0-1 and 10-11 are the ones where the brief and Table 1 disagree: we use HDPE.
MATERIALS = ["HDPE"] + ["CS"] * 9 + ["HDPE"] * 3
BRANCH_FIRST_SEG = 11        # segments 11-12 and 12-13 are in the clarifier branches (half the flow)

# Table 2: sum of minor-loss coefficients K at each location, with a label
ELBOW, GATE = 0.39, 0.10
K_AT = {
    1: (0.51 + 0.62, "reducer+expander"),
    2: (2 * ELBOW, "2 elbows"),
    4: (2 * ELBOW, "2 elbows"),
    6: (2 * ELBOW, "2 elbows"),
    10: (2 * ELBOW, "2 elbows"),
    11: (0.51, "reducer"),
    12: (6 * ELBOW + 3 * GATE, "6 elb+3 gate"),
    13: (6 * ELBOW + 2 * GATE, "6 elb+2 gate"),
}
SUCTION_LENGTH = 5.0                          # m of HDPE per suction line
SUCTION_K = 0.50 + 2 * ELBOW + GATE           # entrance + 2 elbows + 1 gate valve



#  Formulars 

def friction_factor(Re, rel_roughness):
    """Darcy friction factor. Will iterate with Colebrook if not laminar"""
    if Re <= 0:
        return 0.0
    if Re < 2300:
        return 64.0 / Re
    f = 0.25 / (math.log10(rel_roughness / 3.7 + 5.74 / Re ** 0.9)) ** 2     # first guess
    for _ in range(100):
        new = 1.0 / (-2.0 * math.log10(rel_roughness / 3.7 + 2.51 / (Re * math.sqrt(f)))) ** 2
        if abs(new - f) < 1e-13:
            return new
        f = new
    return f


def make_design(v):
    """Pipe diameters for a design velocity v, from D = sqrt(4Q / (pi v)).
    Main pipe: peak flow. Each of the two clarifier branches: half of it. Suction line: average flow."""
    qp = Q_PEAK / 1000.0
    return {"v": v,
            "Dm": math.sqrt(4 * qp / (math.pi * v)),
            "Db": math.sqrt(4 * (qp / 2) / (math.pi * v)),
            "Ds": math.sqrt(4 * (Q_AVG / 1000.0) / (math.pi * V_SUCTION))}


def roughness(material):
    return (EPS_HDPE_MM if material == "HDPE" else EPS_CS_MM) / 1000.0         # metres


def suction_loss(d, q_Ls):
    """Head lost in ONE suction line carrying Q: major + minor losses."""
    D = d["Ds"]
    V = 4 * (q_Ls / 1000.0) / (math.pi * D * D)
    Re = V * D / NU
    f = friction_factor(Re, roughness("HDPE") / D)
    hf = f * SUCTION_LENGTH / D * V * V / (2 * G)
    hm = SUCTION_K * V * V / (2 * G)
    return {"V": V, "Re": Re, "f": f, "hf": hf, "hm": hm, "h": hf + hm}


def discharge_losses(d, Q_Ls):
    """Losses along one path from the pump discharge to the clarifier (basically, from top to bottom).
    The main line carries Q. That means two clarifiers = Q/2 each, since they're parallel.
    Returns (one row per segment, total major loss, total minor loss, branch velocity)."""
    Vm = 4 * (Q_Ls / 1000.0) / (math.pi * d["Dm"] ** 2)
    Vb = 4 * (Q_Ls / 2000.0) / (math.pi * d["Db"] ** 2)
    rows = []
    for i in range(13):
        (x0, z0), (x1, z1) = NODES[i], NODES[i + 1]
        L = math.hypot(x1 - x0, z1 - z0)                       # from x to z 
        in_branch = i >= BRANCH_FIRST_SEG
        D = d["Db"] if in_branch else d["Dm"]
        V = Vb if in_branch else Vm
        Re = V * D / NU
        f = friction_factor(Re, roughness(MATERIALS[i]) / D)
        hf = f * L / D * V * V / (2 * G)                       # friction loss
        node = i + 1                                           # minor losses 
        K, label = K_AT.get(node, (0.0, ""))
        Vk = Vb if node >= 11 else Vm                          # local velocity 
        hm = K * Vk * Vk / (2 * G)                             # minor loss
        rows.append({"i": i, "node": node, "L": L, "mat": MATERIALS[i], "D": D, "V": V, "Re": Re,
                     "f": f, "hf": hf, "K": K, "label": label, "Vk": Vk, "hm": hm, "x": x1, "z": z1})
    return rows, sum(r["hf"] for r in rows), sum(r["hm"] for r in rows), Vb


def static_head():
    return CLARIFIER_Z - RIVER_LEVEL


def system_head(d, Q_Ls, n):
    """Head the pumps must add to push total flow Q with n pumps running"""
    _, hf, hm, Vb = discharge_losses(d, Q_Ls)
    h_suction = suction_loss(d, Q_Ls / n)["h"] if Q_Ls > 0 else 0.0     # each pump has its own suction line
    return static_head() + h_suction + hf + hm + Vb * Vb / (2 * G)


def pump_head(q_Ls):
    """Head of ONE pump at flow Q."""
    if q_Ls <= PUMP_CURVE[0][0]:
        return float(PUMP_CURVE[0][1])
    for (q0, h0), (q1, h1) in zip(PUMP_CURVE, PUMP_CURVE[1:]):
        if q0 <= q_Ls <= q1:
            return h0 + (h1 - h0) * (q_Ls - q0) / (q1 - q0)
    return 0.0


def operating_point(d, n):
    """Where the n-pump curve meets the system curve -> (flow L/s, head m).
    n pumps in parallel share the flow: each carries Q/n at the common head.
    Found by bisection: keep halving the interval where (system head - pump head) changes sign."""
    lo, hi = 0.0, PUMP_CURVE[-1][0] * n
    for _ in range(55):
        mid = (lo + hi) / 2
        if system_head(d, mid, n) - pump_head(mid / n) > 0:
            hi = mid
        else:
            lo = mid
    Q = (lo + hi) / 2
    return Q, pump_head(Q / n)


def brake_kw(Q_Ls, H):
    """Power the pump set draws: rho g Q H / eta."""
    return RHO * G * (Q_Ls / 1000.0) * H / ETA / 1000.0


def pipe_cost(d):
    """Pipe cost: HDPE $250*D^2 per metre, carbon steel $300*D^2 per metre.
    Two identical clarifier branches; one suction line per pump."""
    cost = {"main": 0.0, "branches": 0.0}
    for i in range(13):
        (x0, z0), (x1, z1) = NODES[i], NODES[i + 1]
        L = math.hypot(x1 - x0, z1 - z0)
        in_branch = i >= BRANCH_FIRST_SEG
        D = d["Db"] if in_branch else d["Dm"]
        c = (250.0 if MATERIALS[i] == "HDPE" else 300.0) * D * D * L
        if in_branch:
            cost["branches"] += 2 * c
        else:
            cost["main"] += c
    cost["suction"] = N_PUMPS * 250.0 * d["Ds"] ** 2 * SUCTION_LENGTH
    cost["total"] = cost["main"] + cost["branches"] + cost["suction"]
    return cost


def analyse(v):
    """Putting everything together"""
    d = make_design(float(v))
    ops = {n: operating_point(d, n) for n in (1, 2, 3)}                  
    # fewest pumps that deliver each flow (3 if even three cannot)
    pumps_avg = next((n for n in (1, 2, 3) if ops[n][0] >= Q_AVG - 1e-9), 3)
    pumps_peak = next((n for n in (1, 2, 3) if ops[n][0] >= Q_PEAK - 1e-9), 3)
    meets_avg = ops[pumps_avg][0] >= Q_AVG - 1e-9
    meets_peak = ops[pumps_peak][0] >= Q_PEAK - 1e-9
    Qa, Ha = ops[pumps_avg]                                              # what runs most of the year
    Qp, Hp = ops[pumps_peak]                                             # what runs at peak demand
    P_avg = brake_kw(Qa, Ha)
    hours = ANNUAL_M3 / (Qa / 1000.0 * 3600.0)                           # hours to pump a year's worth of water
    kwh = P_avg * hours
    annual = kwh * PRICE                                                 # electricity, dollars/year
    hp_each = brake_kw(Qp / pumps_peak, Hp) * HP_PER_KW                  # each pump is priced at its peak duty
    pump_each = 1000.0 * math.sqrt(hp_each)                              # pump price = $1000 * sqrt(HP)
    pipes = pipe_cost(d)
    capital = pipes["total"] + N_PUMPS * pump_each
    return {"d": d, "ops": ops, "pumps_avg": pumps_avg, "pumps_peak": pumps_peak,
            "meets_avg": meets_avg, "meets_peak": meets_peak, "feasible": meets_avg and meets_peak,
            "Qa": Qa, "Ha": Ha, "Qp": Qp, "Hp": Hp, "P_avg": P_avg, "hours": hours, "kwh": kwh,
            "annual": annual, "hp_each": hp_each, "pump_each": pump_each, "pipes": pipes,
            "capital": capital, "total": capital + YEARS * annual}


def best_design():
    """The cheapest candidate (over capital + electricity for the whole life) that can deliver the
    flows. Returns (best or None, results for all five velocities)."""
    results = [analyse(v) for v in VELOCITIES]
    ok = [a for a in results if a["feasible"]]
    return (min(ok, key=lambda a: a["total"]) if ok else None), results


def pick(v=None):
    """The design for velocity v, or the recommended one if v is empty."""
    return analyse(v) if v else (best_design()[0] or analyse(2.0))


def npsh(a):
    """Cavitation check at the peak operating point: NPSH available = (Patm - Pv)/rho g - lift - suction losses."""
    q = a["Qp"] / a["pumps_peak"]                                        # flow through one pump
    s = suction_loss(a["d"], q)
    head_abs = (P_ATM_KPA - P_VAP_KPA) * 1000.0 / (RHO * G)
    lift = PUMP_Z - RIVER_LEVEL
    npsha = head_abs - lift - s["h"]
    target = NPSHR + NPSH_MARGIN
    return {"q": q, "s": s, "head_abs": head_abs, "lift": lift, "npsha": npsha,
            "margin": npsha - NPSHR, "target": target, "lower": max(0.0, target - npsha)}


def grade_lines(a):
    """Energy and hydraulic grade lines at the peak operating point.
    EGL starts at river level - suction losses + pump head, then drops by the losses in each segment;
    HGL = EGL - v^2/2g. Returns (one row per location, closure error, suction loss, pump head)."""
    d, Q, H = a["d"], a["Qp"], a["Hp"]
    h_suction = suction_loss(d, Q / a["pumps_peak"])["h"]
    egl = RIVER_LEVEL - h_suction + H                                    # just after the pump
    segments, _, _, Vb = discharge_losses(d, Q)
    Vm = 4 * (Q / 1000.0) / (math.pi * d["Dm"] ** 2)
    rows = [{"node": 0, "x": 0, "z": NODES[0][1], "V": Vm, "egl": egl, "hgl": egl - Vm ** 2 / (2 * G)}]
    for s in segments:
        egl -= s["hf"] + s["hm"]
        V = Vb if s["node"] >= 11 else Vm
        rows.append({"node": s["node"], "x": s["x"], "z": s["z"], "V": V, "egl": egl, "hgl": egl - V ** 2 / (2 * G)})
    for r in rows:
        r["p"] = r["hgl"] - r["z"]                                       # pressure head above the pipe
    closure = rows[-1]["hgl"] - CLARIFIER_Z                              # the outlet must end at the clarifier level
    return rows, closure, h_suction, H


# =====================================================================
#  THE FIVE TASKS AS TEXT  (what the bot posts)
# =====================================================================
def table(headers, rows):
    """Right-aligned text table."""
    rows = [[str(c) for c in r] for r in rows]
    headers = [str(h) for h in headers]
    widths = [max(len(c) for c in col) for col in zip(headers, *rows)]
    fmt = lambda r: " ".join(c.rjust(w) for c, w in zip(r, widths))
    return "\n".join([fmt(headers), " ".join("-" * w for w in widths)] + [fmt(r) for r in rows])


def summary():
    """Five designs + recommended design"""
    best, results = best_design()
    rows = [[f"{a['d']['v']:.1f}", f"{a['d']['Dm']*1000:.0f}", a["pumps_avg"], a["pumps_peak"],
             f"{a['Qa']:.0f}", f"{a['Qp']:.0f}", f"{a['capital']:,.0f}", f"{a['total']:,.0f}",
             "OK" if a["feasible"] else "FAILS"] for a in results]
    text = ("PROJECT SUMMARY\n\n"
            + table(["v", "D mm", "n_avg", "n_pk", "Q_avg", "Q_pk", "capital $", "total $", "hydr."], rows))
    if not best:
        return text + "\n\nNo feasible design with the current inputs."
    n = npsh(best)
    return text + (
        f"\n\nRECOMMENDED: v = {best['d']['v']} m/s -> main {best['d']['Dm']*1000:.0f} mm, "
        f"branches {best['d']['Db']*1000:.0f} mm, suction {best['d']['Ds']*1000:.0f} mm\n"
        f"  average: {best['pumps_avg']} pump(s), {best['Qa']:.1f} L/s, {best['Ha']:.1f} m, {best['P_avg']:.1f} kW\n"
        f"  peak:    {best['pumps_peak']} pump(s), {best['Qp']:.1f} L/s, {best['Hp']:.1f} m\n"
        f"  {YEARS:.0f}-yr total ${best['total']:,.0f} (capital ${best['capital']:,.0f})\n"
        f"  NPSHA {n['npsha']:.2f} m vs NPSHR {NPSHR:.1f} m -> margin {n['margin']:+.2f} m"
        + (f"; lower pumps ~{math.ceil(n['lower'] * 10) / 10:.1f} m" if n["lower"] > 0 else ""))


def task1(v=None):
    """1: pipe sizes and losses. No velocity: the five candidates compared.
    With a velocity: the segment-by-segment major and minor losses of that design."""
    if v:
        return task1_segments(v)
    rows = []
    for vel in VELOCITIES:
        d = make_design(vel)
        _, hf, hm, Vb = discharge_losses(d, Q_PEAK)
        H_sys = static_head() + suction_loss(d, Q_AVG)["h"] + hf + hm + Vb ** 2 / (2 * G)
        rows.append([f"{vel:.1f}", f"{d['Dm']*1000:.0f}", f"{d['Db']*1000:.0f}",
                     f"{hf:.2f}", f"{hm:.2f}", f"{hf+hm:.2f}", f"{H_sys:.1f}"])
    d0 = make_design(1.0)                                  # the suction lines are the same for every design
    s = suction_loss(d0, Q_AVG)
    return (f"TASK 1 - pipe sizing at peak {Q_PEAK:.0f} L/s ({Q_PEAK/2:.0f} L/s per clarifier branch)\n\n"
            + table(["v m/s", "D main mm", "D branch mm", "major m", "minor m", "h_loss m", "H_sys m"], rows)
            + f"\n\nSuction lines (all designs): D = {d0['Ds']*1000:.0f} mm for {Q_AVG:.0f} L/s "
              f"at {V_SUCTION} m/s,\n  losses {s['h']:.3f} m (sum K = {SUCTION_K:.2f})."
            + f"\nH_sys = static {static_head():.0f} m + suction ({Q_AVG:.0f} L/s/pump) + h_loss + exit v^2/2g"
            + "\n(one flow path river -> clarifier)")


def task1_segments(v):
    d = analyse(v)["d"]
    rows, hf, hm, _ = discharge_losses(d, Q_PEAK)
    body = [[f"{r['i']}-{r['node']}", r["mat"], f"{r['L']:.2f}", f"{r['D']*1000:.0f}", f"{r['V']:.2f}",
             f"{r['Re']:.2e}", f"{r['f']:.4f}", f"{r['hf']:.3f}",
             f"{r['K']:.2f}" if r["K"] else "-", f"{r['hm']:.3f}" if r["K"] else "-"] for r in rows]
    return (f"TASK 1 - losses at v = {d['v']} m/s, Q = {Q_PEAK:.0f} L/s  "
            f"(D main {d['Dm']*1000:.0f} mm, D branch {d['Db']*1000:.0f} mm)\n\n"
            + table(["seg", "mat", "L m", "D mm", "V m/s", "Re", "f", "hf m", "sumK", "hm m"], body)
            + f"\n\nmajor = {hf:.3f} m   minor = {hm:.3f} m   total = {hf+hm:.3f} m"
            + "\nsegment length L = sqrt(dx^2 + dz^2); minor loss at a location uses the local velocity"
            + "\n(loc 1-10: main pipe, loc 11-13: branch pipe)")


def task2(v=None):
    """Task 2: where 1, 2 and 3 pumps operate, how many are needed, and the power."""
    a = pick(v)
    rows = []
    for n in (1, 2, 3):
        Q, H = a["ops"][n]
        rows.append([n, f"{Q:.1f}", f"{H:.1f}", f"{Q/n:.1f}", f"{brake_kw(Q, H):.1f}",
                     "yes" if Q >= Q_AVG else "no", "yes" if Q >= Q_PEAK else "no"])
    return (f"TASK 2 - operating points, v = {a['d']['v']} m/s (D main {a['d']['Dm']*1000:.0f} mm)\n\n"
            + table(["pumps", "Q L/s", "H m", "q/pump", "kW", ">=avg?", ">=peak?"], rows)
            + f"\n\nAverage ({Q_AVG:.0f} L/s): {a['pumps_avg']} pump(s)" + ("" if a["meets_avg"] else " - NOT MET")
            + f"  ->  Q = {a['Qa']:.1f} L/s, H = {a['Ha']:.1f} m, {a['P_avg']:.1f} kW"
            + f"\nPeak    ({Q_PEAK:.0f} L/s): {a['pumps_peak']} pump(s)" + ("" if a["meets_peak"] else " - NOT MET")
            + f"  ->  Q = {a['Qp']:.1f} L/s, H = {a['Hp']:.1f} m"
            + f"\nPower = rho g Q H / eta, eta = {ETA*100:.1f} %  (brake power of the pump set)")


def task3():
    """3: capital cost, electricity, and the cheapest design."""
    best, results = best_design()
    mark = lambda a: " <" if a is best else ""
    capital = [[f"{a['d']['v']:.1f}", f"{a['pipes']['main']:,.0f}", f"{a['pipes']['branches']:,.0f}",
                f"{a['pipes']['suction']:,.0f}", f"{a['hp_each']:.1f}", f"{N_PUMPS*a['pump_each']:,.0f}",
                f"{a['capital']:,.0f}"] for a in results]
    running = [[f"{a['d']['v']:.1f}", a["pumps_avg"], f"{a['Qa']:.1f}", f"{a['P_avg']:.1f}",
                f"{a['hours']:,.0f}", f"{a['kwh']:,.0f}", f"{a['annual']:,.0f}",
                f"{a['total']:,.0f}{mark(a)}", "OK" if a["feasible"] else "FAILS"] for a in results]
    text = (f"TASK 3 - economics ({YEARS:.0f}-yr, no discounting / inflation / maintenance)\n\n"
            "CAPITAL ($)\n"
            + table(["v", "main pipe", "branches", "suction", "HP/pump", "3 pumps", "capital"], capital)
            + "\n\nOPERATING ($)\n"
            + table(["v", "n_avg", "Q_avg", "kW", "hours/yr", "kWh/yr", "$/yr", "total", "hydr."], running))
    if best:
        text += (f"\n\nLOWEST TOTAL among feasible designs (<): v = {best['d']['v']} m/s "
                 f"(D main {best['d']['Dm']*1000:.0f} mm, D branch {best['d']['Db']*1000:.0f} mm) "
                 f"= ${best['total']:,.0f}")
    else:
        text += "\n\nNo candidate meets both the average and peak flow.."
    return text + (f"\n\nHours = {ANNUAL_M3:,.0f} m3 / Q_avg.  Pump price = 1000*sqrt(HP) each, "
                   f"HP at the peak operating point.")


def task4(v=None):
    """4: cavitation check (NPSH available vs required)."""
    a = pick(v)
    n = npsh(a)
    ok = n["margin"] >= 0
    text = (f"4 - cavitation check, design v = {a['d']['v']} m/s, peak operating point\n\n"
            f"{a['pumps_peak']} pump(s) at peak -> {n['q']:.1f} L/s per pump\n"
            f"Suction line: D = {a['d']['Ds']*1000:.0f} mm, V = {n['s']['V']:.2f} m/s, "
            f"hf = {n['s']['hf']:.3f} m, hm = {n['s']['hm']:.3f} m (sum K = {SUCTION_K:.2f})\n\n"
            f"(Patm - Pv)/rho g = {n['head_abs']:.2f} m\n"
            f"- suction lift     = {n['lift']:.2f} m\n"
            f"- suction losses   = {n['s']['h']:.3f} m\n"
            f"NPSHA             = {n['npsha']:.2f} m\n"
            f"NPSHR             = {NPSHR:.2f} m\n"
            f"margin            = {n['margin']:+.2f} m   ->  "
            + ("OK (no cavitation expected)" if ok and n["margin"] >= NPSH_MARGIN
               else "MARGINAL" if ok else "CAVITATION RISK"))
    if n["lower"] > 0:
        low = math.ceil(n["lower"] * 10) / 10
        text += (f"\n\nTo reach NPSHR + {NPSH_MARGIN:.1f} m = {n['target']:.1f} m: lower the pump "
                 f"centreline by about {low:.1f} m (to ~{PUMP_Z - low:.1f} m), or use a larger "
                 f"suction line / fewer fittings.")
    return text


def task5(v=None):
    """5: hydraulic and energy grade lines along the pipeline at peak flow."""
    a = pick(v)
    rows, closure, h_suction, H = grade_lines(a)
    body = [[r["node"], r["x"], f"{r['z']:.0f}", f"{r['V']:.2f}", f"{r['egl']:.2f}",
             f"{r['hgl']:.2f}", f"{r['p']:.2f}"] for r in rows]
    text = (f"TASK 5 - HGL/EGL at peak, v = {a['d']['v']} m/s, {a['pumps_peak']} pump(s), Q = {a['Qp']:.1f} L/s\n"
            f"river {RIVER_LEVEL:.0f} m -> suction loss {h_suction:.2f} m -> pump adds {a['Hp']:.1f} m\n\n"
            + table(["loc", "x m", "z m", "V m/s", "EGL m", "HGL m", "p/rho g m"], body)
            + f"\n\nclosure error at outlet = {closure:+.4f} m (should be ~0)")
    negative = [r["node"] for r in rows if r["p"] < -0.005]
    if negative:
        text += (f"\nWARNING: negative pressure head at loc {', '.join(map(str, negative))} "
                 f"(HGL below the pipe -> vacuum / air-release issue)")
    return text


if __name__ == "__main__":
    v = float(sys.argv[1]) if len(sys.argv) > 1 else pick()["d"]["v"]      # default: the recommended design
    for text in (summary(), task1(), task1(v), task2(v), task3(), task4(v), task5(v)):
        print(text + "\n\n" + "=" * 78 + "\n")
