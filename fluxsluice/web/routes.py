PREFIX = "/sluice/v1/"
ROUTES = {
    "samples": ("GET", "samples"), "sample": ("POST", "load_sample"),
    "catalog": ("GET", "catalog"), "graph": ("POST", "ingest"), "document": ("POST", "document"),
    "solve": ("POST", "calculate"), "replay": ("POST", "replay"), "edge": ("POST", "inspect"),
    "decompose": ("POST", "dissect"), "cut": ("POST", "choose_cut"), "compare": ("POST", "compare"),
    "attribute": ("POST", "attribute"), "attribution": ("POST", "attribute"),
    "certificate": ("POST", "export"), "verify": ("POST", "verify"), "target": ("POST", "target"),
}
