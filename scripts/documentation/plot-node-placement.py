from pathlib import Path
import json
from matplotlib import rc_context
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch

ROOT = Path(__file__).resolve().parents[2]
CAT = ROOT / "terraform/modules/cluster/files/pools.json"
OUT = ROOT / "docs/architecture"
INK, MUTED, BACK, BORDER = "#15384a", "#496778", "#edf6f7", "#bfd3dc"
LINK = "https://github.com/astrivant/outsystems/blob/main/"
IIS = "helm/outsystems/templates/iis/deployment.yaml"
SQL = "helm/outsystems/templates/sql/statefulset.yaml"
POOLS = "terraform/modules/cluster/files/pools.json"
GROUPS = [
    ("default", "GKE system and unclassified pods", "linux-default-od", POOLS),
    ("core", "Core controllers and add-ons", "linux-core-od", "helm/outsystems/values.yaml"),
    ("observability", "Monitoring workloads", "linux-observability-spot linux-observability-od", POOLS),
    ("iis-read", "Storefront and catalog IIS pods [D]", "win-iis-read-od", IIS),
    ("iis-write", "Orders and inventory IIS pods [D]", "win-iis-write-od", IIS),
    ("sql-write", "One chart-managed SQL writer [STS]", "linux-sql-write-od win-sql-write-od", SQL),
    ("sql-read", "Optional: configured readable replica", "linux-sql-read-od win-sql-read-od", SQL),
    ("sql-services", "Optional: queued read, write and collector [D]", "linux-sql-services-spot linux-sql-services-od", "helm/outsystems/templates/queued/deployment.yaml"),
    ("load", "Traffic generator [Job] · dedicated subnet", "linux-load-spot linux-load-od", "helm/outsystems/templates/load/job.yaml"),
]

def render(catalog, output):
    """Render the Terraform catalog in Cloud's pool-card style."""
    assert {key for _, _, keys, _ in GROUPS for key in keys.split()} == set(catalog)
    figure = Figure(figsize=(15, 9.15), facecolor=BACK)
    FigureCanvasAgg(figure)
    ax = figure.add_axes((0, 0, 1, 1), xlim=(0, 15), ylim=(9.15, 0))
    ax.axis("off")
    ax.text(0.4, 0.52, "Relay Supply · GKE workload placement", size=24, weight="bold", color=INK)
    ax.text(0.4, 0.90, "Terraform pool catalog · Helm OS and role selectors", size=12, color=MUTED)
    ax.text(0.4, 1.22, "Configured eligibility, not live occupancy. Bounds are totals per pool, not per zone.", size=11, color=MUTED)
    for idx, (name, workload, keys, source) in enumerate(GROUPS):
        x, y = 0.35 + (idx % 2) * 7.35, 1.53 + (idx // 2) * 1.32
        members = [catalog[k] for k in keys.split()]
        href = LINK + source
        accent = "#337e93" if any(m["spot"] for m in members) else "#617498"
        ax.add_patch(FancyBboxPatch((x, y), 6.95, 1.18, boxstyle="round,pad=0.015,rounding_size=0.08",
                                   facecolor="white", edgecolor=BORDER, linewidth=0.8))
        ax.text(x + .18, y + .28, name, size=15, weight="bold", color=accent, url=href)
        ax.text(x + .18, y + .59, workload, size=13, color=INK)
        for row, pool in enumerate(members):
            cap = "Spot" if pool["spot"] else "on-demand"
            detail = f'{pool["os"]} · {cap} · {pool["machine_type"]} · {pool["min"]}–{pool["max"]} nodes'
            ax.text(x + .18, y + .84 + row * .22, detail, size=11, color=MUTED)
    ax.text(.4, 8.35, "D Deployment · STS StatefulSet · Job Kubernetes Job", size=11, color=INK, weight="bold")
    ax.text(.4, 8.64, "Linux and Windows SQL are alternatives. Shared Spot/on-demand labels do not establish preference.", size=11, color=MUTED)
    ax.text(.4, 8.94, "Click a pool-class heading in the SVG to see its declaration or workload template.", size=11, color=MUTED)
    with rc_context({"svg.hashsalt": "relay-supply-placement", "svg.fonttype": "none"}):
        figure.savefig(output / "node-placement.png", dpi=144)
        figure.savefig(output / "node-placement.svg", metadata={"Date": None})

if __name__ == "__main__":
    render(json.loads(CAT.read_text()), OUT)
