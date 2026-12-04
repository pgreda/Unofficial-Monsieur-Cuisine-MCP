"""Recipe operations for the Monsieur Cuisine MCP server.

Split into cohesive modules (client, devices, search, favorites, ingredients,
nutrients, media, payloads, lifecycle, authoring). This re-exports the public
functions the MCP tools call, so `from . import recipes; recipes.create_recipe`
keeps working unchanged.
"""
from .authoring import create_recipe, edit_recipe, get_recipe_creation_options
from .client import MCRequestError
from .favorites import (
    add_favorite_recipe,
    list_favorite_recipes,
    remove_favorite_recipe,
)
from .ingredients import search_ingredients
from .lifecycle import (
    delete_recipe,
    list_my_recipes,
    publish_recipe,
    restore_recipe,
)
from .lists import (
    add_recipes_to_list,
    create_custom_list,
    delete_custom_list,
    list_custom_lists,
    list_recipes_in_list,
    remove_recipes_from_list,
    rename_custom_list,
)
from .search import get_recipe, get_recipe_filters, search_recipes

__all__ = [
    "MCRequestError",
    "add_favorite_recipe",
    "add_recipes_to_list",
    "create_custom_list",
    "create_recipe",
    "delete_custom_list",
    "delete_recipe",
    "edit_recipe",
    "get_recipe",
    "get_recipe_creation_options",
    "get_recipe_filters",
    "list_custom_lists",
    "list_favorite_recipes",
    "list_my_recipes",
    "list_recipes_in_list",
    "publish_recipe",
    "remove_favorite_recipe",
    "remove_recipes_from_list",
    "rename_custom_list",
    "restore_recipe",
    "search_ingredients",
    "search_recipes",
]
