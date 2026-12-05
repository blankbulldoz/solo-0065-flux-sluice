PREFIX = "/sluice/v1/"
ROUTES = {
    "samples": ("GET", "samples"), "sample": ("POST", "load_sample"),
    "catalog": ("GET", "catalog"), "graph": ("POST", "ingest"), "document": ("POST", "document"),
    "solve": ("POST", "calculate"), "replay": ("POST", "replay"), "edge": ("POST", "inspect"),
    "decompose": ("POST", "dissect"), "cut": ("POST", "choose_cut"), "compare": ("POST", "compare"),
    "certificate": ("POST", "export"), "verify": ("POST", "verify"), "target": ("POST", "target"),
    "bounded-solve": ("POST", "bounded_calculate"),
    "bounded-certificate": ("POST", "bounded_export"),
    "bounded-verify": ("POST", "bounded_verify"),
}
