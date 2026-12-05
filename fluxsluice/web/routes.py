PREFIX = "/sluice/v1/"
ROUTES = {
    "samples": ("GET", "samples"), "sample": ("POST", "load_sample"),
    "catalog": ("GET", "catalog"), "graph": ("POST", "ingest"), "document": ("POST", "document"),
    "solve": ("POST", "calculate"), "replay": ("POST", "replay"), "edge": ("POST", "inspect"),
    "decompose": ("POST", "dissect"), "cut": ("POST", "choose_cut"), "compare": ("POST", "compare"),
    "certificate": ("POST", "export"), "verify": ("POST", "verify"), "target": ("POST", "target"),
    "temporal-examples": ("GET", "temporal_examples"),
    "temporal-example": ("POST", "temporal_example"),
    "temporal-solve": ("POST", "temporal_solve"),
    "temporal-verify": ("POST", "temporal_verify"),
}

# 时段计划的密集班次 JSON 可能超过静态图的 256KB 正文上限。
LARGE_BODY_ROUTES = {"temporal-solve", "temporal-verify", "temporal-example"}
