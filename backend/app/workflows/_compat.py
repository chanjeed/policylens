"""Support integrations that replace a worker function on its former module."""


def worker_entrypoint(current, original, legacy_module):
    # A workflow override wins even if a test restored the old module's attribute.
    if current is not original:
        return current
    # Legacy re-exports use __getattr__. Only explicit assignments appear in vars().
    return vars(legacy_module).get(original.__name__, current)
