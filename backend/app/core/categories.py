"""Configuration-driven project category definitions.

Adding a new service category here does not require editing AI engine code.
"""

from pydantic import BaseModel, Field


class CategoryContext(BaseModel):
    """Optional category guidance passed into Engine 2 without hardcoding engine logic."""

    category_id: str = Field(..., min_length=1)
    display_name: str = Field(..., min_length=1)
    focus_areas: list[str] = Field(default_factory=list)


DEFAULT_CATEGORIES: dict[str, CategoryContext] = {
    "website_development": CategoryContext(
        category_id="website_development",
        display_name="Website Development",
        focus_areas=[
            "pages_and_content",
            "responsive_layout",
            "forms_and_integrations",
            "hosting_and_domain",
            "cms_or_ecommerce",
        ],
    ),
    "mobile_app_development": CategoryContext(
        category_id="mobile_app_development",
        display_name="Mobile Application Development",
        focus_areas=["platforms_ios_android", "authentication", "offline_support", "store_release"],
    ),
    "software_development": CategoryContext(
        category_id="software_development",
        display_name="Software Development",
        focus_areas=["core_workflows", "user_roles", "data_model", "integrations", "security"],
    ),
    "ui_ux_graphic_design": CategoryContext(
        category_id="ui_ux_graphic_design",
        display_name="UI/UX and Graphic Design",
        focus_areas=["brand_guidelines", "deliverable_formats", "revisions", "target_screens"],
    ),
    "ai_ml_development": CategoryContext(
        category_id="ai_ml_development",
        display_name="AI/ML Development",
        focus_areas=["data_sources", "evaluation_criteria", "latency_and_cost", "human_oversight"],
    ),
    "automation": CategoryContext(
        category_id="automation",
        display_name="Automation",
        focus_areas=["triggers", "connected_tools", "error_handling", "rate_limits"],
    ),
    "other": CategoryContext(
        category_id="other",
        display_name="Other",
        focus_areas=["scope", "timeline", "responsibilities", "constraints"],
    ),
}
