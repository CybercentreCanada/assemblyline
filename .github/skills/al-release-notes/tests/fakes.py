from typing import Any

from fetch import NotFound


def fake_get_json(responses: dict[str, Any]):
    def get_json(url: str) -> Any:
        get_json.calls.append(url)
        if url not in responses:
            raise NotFound(url)
        return responses[url]

    get_json.calls = []
    return get_json
