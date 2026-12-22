#!/usr/bin/env python3
"""F7005MV3 gate for the daily scheduled build.

Manual workflow_dispatch: always build with the requested upstream_ref.
Schedule: follow fxfall/ZWRT `next`; build only when there are relevant commits and
  - a critical-path commit (PON/2.5G PHY/DHCP/cold-boot/panic), or
  - >= 3 days since last release AND >= 5 relevant commits, or
  - >= 7 days since last release (fallback, with at least one relevant commit).
"""
import datetime
import json
import os
import re
import subprocess
import sys

UPSTREAM_REPO = "fxfall/ZWRT"
UPSTREAM_BRANCH = "next"
DAYS_MIN = 3
DAYS_FALLBACK = 7
MIN_RELEVANT = 5

CRITICAL_RE = re.compile(
    r"(\bpon\b|zte-pon|2\.5g|rtl8221|serdes|pll|bosa|apd|"
    r"gpon|epon|xgpon|dhcp|cold[- ]?boot|冷启动|panic|watchdog|oops|\bsfp\b|\blos\b|"
    r"optical|光|bootloop|boot loop)",
    re.I,
)
RELEVANT_RE = re.compile(
    r"(pon|zx2791|npu|zfp|prism|flowproxy|iptv|omcproxy|msd|mcfast|tcpdump|tailscale|"
    r"zerotier|samba|shadow|exfat|vfat|ntfs|usb|xhci|kernel|conntrack|nft|flowtable|fw4|"
    r"dhcp|board\.json|base-files|lumen|fullconenat|wireguard|tproxy|qos|sqm|audit|"
    r"panic|watchdog|cold|driver|phy|serdes|gpon|epon|offload|netfilter|mt76|wifi)",
    re.I,
)
OTHER_MODEL_RE = re.compile(
    r"\b(zx279132|zx279131|zx279128|zx279201|zx279051|g7615|g7715|f7615|f7015|f4610|"
    r"f7610|hx5|sr1010|sr7420|dcmg\d*|sk-d8\d+|t60g|z500|redmi|fttr)\b", re.I
)
OUR_RE = re.compile(
    r"zx279133|f7005|zte-pon-tools|luci-app-zte-pon|sqm-npu|fnoffload|iptv|prism|"
    r"flowproxy|mcfast|fullconenat|tailscale|zerotier|samba|shadow|exfat|xhci|zx-sec|"
    r"sec arena|bttl", re.I
)


def is_relevant(msg):
    if not RELEVANT_RE.search(msg):
        return False
    if OTHER_MODEL_RE.search(msg) and not OUR_RE.search(msg):
        return False
    return True
RELEVANT_PATH_RE = re.compile(
    r"^(target/linux/zte/|package/zte/|package/fxfall/|"
    r"package/network/services/(mcfast|dae)/|package/kernel/|package/base-files/|"
    r"package/network/config/firewall/|package/network/services/dnsmasq/|"
    r"feeds\.conf\.default|target/linux/generic/)"
)


def gh(*args):
    r = subprocess.run(["gh", *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"gh {' '.join(args)} failed: {r.stderr.strip()[:400]}")
    return r.stdout.strip()


def gh_json(*args):
    out = gh(*args)
    return json.loads(out) if out else None


def write_outputs(should, upstream_ref):
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
        fh.write(f"should={'true' if should else 'false'}\n")
        fh.write(f"upstream_ref={upstream_ref}\n")


def last_built_sha(repo):
    rels = gh_json("api", f"repos/{repo}/releases?per_page=30") or []
    for rel in rels:
        if rel.get("draft"):
            continue
        body = rel.get("body") or ""
        m = re.search(r"^upstream_sha=([0-9a-f]{40})\s*$", body, re.M)
        if m:
            return m.group(1), rel.get("published_at") or rel.get("created_at"), rel.get("tag_name")
        m = re.search(r"@([0-9a-f]{40})", body)
        if m:
            return m.group(1), rel.get("published_at") or rel.get("created_at"), rel.get("tag_name")
        m = re.search(r"（([0-9a-f]{12,40})）", body)
        if m:
            short = m.group(1)
            try:
                full = gh("api", f"repos/{UPSTREAM_REPO}/commits/{short}", "--jq", ".sha")
            except Exception:
                full = None
            if full and re.fullmatch(r"[0-9a-f]{40}", full):
                return full, rel.get("published_at") or rel.get("created_at"), rel.get("tag_name")
    return None, None, None


def main():
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    summary = []

    if event == "workflow_dispatch":
        ref = (os.environ.get("INPUT_UPSTREAM_REF") or "master").strip()
        print(f"manual build requested: upstream_ref={ref}")
        write_outputs(True, ref)
        return

    head = gh("api", f"repos/{UPSTREAM_REPO}/commits/{UPSTREAM_BRANCH}", "--jq", ".sha")
    last, last_date, last_tag = last_built_sha(repo)
    now = datetime.datetime.now(datetime.timezone.utc)
    summary.append(f"### F7005MV3 scheduled gate {now.isoformat()}")
    summary.append(f"- upstream {UPSTREAM_REPO}@{UPSTREAM_BRANCH} head={head}")
    summary.append(f"- last built sha={last} tag={last_tag} date={last_date}")

    def finish(should, ref, final_summary):
        print("\n".join(final_summary))
        sp = os.environ.get("GITHUB_STEP_SUMMARY")
        if sp:
            with open(sp, "a", encoding="utf-8") as fh:
                fh.write("\n".join(final_summary) + "\n")
        write_outputs(should, ref)

    if not last:
        summary.append("- no previous release state found -> build")
        finish(True, head, summary)
        return
    if head == last:
        summary.append("- upstream unchanged -> skip")
        finish(False, head, summary)
        return

    days = (now - datetime.datetime.fromisoformat(last_date.replace("Z", "+00:00"))).total_seconds() / 86400.0
    try:
        comp = gh_json("api", f"repos/{UPSTREAM_REPO}/compare/{last}...{head}")
        commits = comp.get("commits", [])
        files = [f.get("filename", "") for f in comp.get("files", [])]
        msgs = [(c.get("sha", "")[:10], (c.get("commit", {}).get("message") or "").splitlines()[0]) for c in commits]
        relevant = [c for c in msgs if is_relevant(c[1])]
        if not relevant:
            # messages can be generic; fall back to changed paths
            rel_files = [f for f in files if RELEVANT_PATH_RE.search(f)]
            if rel_files:
                relevant = [("(paths)", ", ".join(rel_files[:5]))]
        critical = [c for c in msgs if is_relevant(c[1]) and CRITICAL_RE.search(c[1])]
        if not critical:
            crit_files = [f for f in files if f.startswith("target/linux/zte/patches-7.3/") and re.search(r"pon|serdes|phy|pll", f, re.I)]
            if crit_files:
                critical = [("(paths)", ", ".join(crit_files[:3]))]
        summary.append(
            f"- compare: total_commits={len(msgs)} relevant={len(relevant)} critical={len(critical)} "
            f"changed_files={len(files)} days_since_release={days:.2f}"
        )
        if relevant:
            summary.append("- relevant samples: " + " | ".join(f"{s} {m[:70]}" for s, m in relevant[:6]))
        if critical:
            summary.append("- critical samples: " + " | ".join(f"{s} {m[:70]}" for s, m in critical[:6]))
    except Exception as e:
        # if compare fails (force-push/shallow history), be conservative: count as relevant; build if >=3 days
        summary.append(f"- compare failed ({e}); fall back to date rule")
        n_relevant, n_critical, days = None, None, days
        if days >= DAYS_MIN:
            summary.append(f"- fallback: days {days:.1f} >= {DAYS_MIN} -> build")
            finish(True, head, summary)
            return
        summary.append("- fallback: too soon -> skip")
        finish(False, head, summary)
        return

    n_rel, n_crit = len(relevant), len(critical)
    if n_rel == 0:
        summary.append("- no relevant commits -> skip")
        finish(False, head, summary)
        return
    if n_crit > 0:
        summary.append(f"- critical commit(s) present ({n_crit}) -> build")
        finish(True, head, summary)
        return
    if days >= DAYS_FALLBACK:
        summary.append(f"- days {days:.1f} >= fallback {DAYS_FALLBACK} -> build")
        finish(True, head, summary)
        return
    if days >= DAYS_MIN and n_rel >= MIN_RELEVANT:
        summary.append(f"- days {days:.1f} >= {DAYS_MIN} and relevant {n_rel} >= {MIN_RELEVANT} -> build")
        finish(True, head, summary)
        return
    summary.append(f"- below thresholds (days={days:.1f}, relevant={n_rel}, critical=0) -> skip")
    finish(False, head, summary)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"GATE ERROR: {e}", file=sys.stderr)
        sys.exit(1)
