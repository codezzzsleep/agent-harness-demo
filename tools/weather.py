from typing import Annotated

from pydantic import Field


FORECASTS = {"guangzhou": "rain", "hangzhou": "sunny", "广州": "rain", "杭州": "sunny"}


def register(registry):
    @registry.tool
    def weather(city: Annotated[str, Field(min_length=1, max_length=80)]):
        """Get simulated weather for Guangzhou or Hangzhou. Label it as mock data."""
        forecast = FORECASTS.get(city.strip().lower())
        if not forecast:
            return {"mock": True, "error": "unknown_city"}
        return {"mock": True, "city": city, "forecast": forecast}
