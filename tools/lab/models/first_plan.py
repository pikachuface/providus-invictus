"""Accept only unchanged imports and creates, at least one of each."""


def accepts(resource_changes):
    seen = set()
    for resource in resource_changes:
        change = resource["change"]
        action = "no-op" if "importing" in change else "create"
        if change["actions"] != [action]:
            return False
        seen.add(action)
    return seen == {"no-op", "create"}
