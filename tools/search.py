import os
from typing import Annotated

import httpx
from pydantic import Field


def register(registry, confirm):
    @registry.tool
    def search(query: Annotated[str, Field(max_length=400, pattern=r'\S')],
               limit: Annotated[int, Field(ge=1, le=5)] = 3):
        """Search the public web after approval. Cite result URLs. Never send private data."""
        query = query.strip()
        if not confirm or not confirm(f'sending this query to Tavily: {query!r}'):
            return {'error': 'permission_denied'}
        key = os.getenv('TAVILY_API_KEY', '').strip()
        headers = {'Authorization': f'Bearer {key}'} if key else {}
        try:
            response = httpx.post(
                'https://api.tavily.com/search', timeout=10, headers=headers,
                json={'query': query, 'max_results': limit, 'search_depth': 'basic'},
            )
            response.raise_for_status()
            data = response.json()
        except httpx.TimeoutException:
            return {'error': 'search_timeout'}
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 401:
                return {'error': 'check_TAVILY_API_KEY_in_dotenv'}
            return {'error': 'search_http_error', 'status': exc.response.status_code}
        except httpx.RequestError:
            return {'error': 'search_unavailable'}
        except ValueError:
            return {'error': 'invalid_search_response'}

        if not isinstance(data, dict) or not isinstance(data.get('results'), list):
            return {'error': 'invalid_search_response'}
        results = []
        for item in data['results'][:limit]:
            if not isinstance(item, dict) or not all(
                isinstance(item.get(key), str) for key in ('title', 'url', 'content')
            ):
                return {'error': 'invalid_search_response'}
            results.append({'title': item['title'][:200], 'url': item['url'],
                            'snippet': item['content'][:600]})
        return {'results': results}
