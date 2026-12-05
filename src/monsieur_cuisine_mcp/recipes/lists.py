"""The logged-in user's custom favourite lists.

The web app's "My favourites" page groups bookmarks into user-created lists.
A bookmark is stored per (recipe, list) pair, so the same recipe can sit in
several lists without being duplicated: ``list_id 0`` is the implicit
"default" list that holds every bookmarked recipe.

All calls go through the site's session-authenticated ``/proxy-api``, like
``favorites.py``, so they need a saved login session
(``uv run monsieur-cuisine-mcp-login``) and only ever touch the caller's own
account:

* ``api/v1/bookmarks/customList`` - GET lists, POST create, PUT rename,
  DELETE delete.
* ``api/v2/bookmarks/recipe`` - POST adds a (recipe, list) bookmark, PUT with
  ``isActive: false`` removes exactly that pair; adding ``forceDelete``
  un-bookmarks the recipe entirely, from every list.
* ``api/v2/bookmarks/recipe/details/page/{p}/size/{s}?filters[listId]=N`` -
  the recipes inside one list.
"""
import logging

from ..config import MC_API_DEFAULT_LANGUAGE
from .client import _call_proxy_api

logger = logging.getLogger(__name__)

# The implicit list that always exists and holds every bookmark.
DEFAULT_LIST_ID = 0
# Limits enforced by the web app's own "create list" dialog.
MAX_LISTS = 50
MAX_LIST_NAME_LENGTH = 50


def _lists_from(data: dict) -> list[dict]:
    return (data.get("data") or {}).get("customFavoritesLists") or []


async def _require_list(list_id: int, language: str) -> dict:
    """Return the account's list with this id, or raise ValueError.

    The bookmark endpoints accept an unknown listId and still report success
    (a POST then only bookmarks the recipe, a PUT does nothing), so a wrong id
    would otherwise look like it worked.
    """
    current = {item.get("id"): item for item in _lists_from(await list_custom_lists(language))}
    if list_id not in current:
        raise ValueError(f"No list with id {list_id}; call list_custom_lists for the valid ids.")
    return current[list_id]


async def _list_member_ids(list_id: int, language: str) -> set[int]:
    """The translationIds of every recipe in a list, across all pages."""
    ids, page = set(), 1
    while True:
        data = (await _list_page(list_id, page, 50, "date", "DESC", language)).get("data") or {}
        ids |= {item.get("translationId") for item in data.get("bookmarks") or []}
        if page >= (data.get("totalPage") or 1):
            return ids
        page += 1


async def list_custom_lists(language: str = MC_API_DEFAULT_LANGUAGE) -> dict:
    """List every custom list of the logged-in user.

    The response's ``customFavoritesLists`` starts with the ``default`` list
    (``id 0``, one entry per bookmark); the others are the user-created lists,
    each with its ``recipeCount`` and up to four ``coverPhoto`` urls.
    """
    data = await _call_proxy_api("api/v1/bookmarks/customList", method="GET", language=language)
    logger.debug("Fetched %d custom lists", len(_lists_from(data)))
    return data


async def create_custom_list(name: str, language: str = MC_API_DEFAULT_LANGUAGE) -> dict:
    """Create a custom list and return the refreshed list collection, with the
    new list added as ``createdList``.

    ``name`` is trimmed and must be 1-50 characters (the site's own limit);
    the server also refuses more than 50 lists per account, so that case is
    reported clearly before the call. Names need not be unique, which is why
    the new list is returned by id rather than left to be found by name.
    """
    new_name = (name or "").strip()
    if not new_name:
        raise ValueError("A list name is required.")
    if len(new_name) > MAX_LIST_NAME_LENGTH:
        raise ValueError(f"A list name can be at most {MAX_LIST_NAME_LENGTH} characters.")

    existing = await list_custom_lists(language)
    lists = _lists_from(existing)
    custom = [item for item in lists if item.get("id") != DEFAULT_LIST_ID]
    if len(custom) >= MAX_LISTS:
        raise ValueError(f"The account already has the maximum of {MAX_LISTS} lists; delete one first.")

    # The web app appends a list with the next sequence number; the sort order
    # of the list grid follows it.
    seq_no = max((item.get("seqNo") or 0 for item in lists), default=0) + 1
    data = await _call_proxy_api(
        "api/v1/bookmarks/customList",
        method="POST",
        language=language,
        payload=[{"name": new_name, "seqNo": seq_no}],
    )
    before_ids = {item.get("id") for item in lists}
    new = [item for item in _lists_from(data) if item.get("id") not in before_ids]
    if new:
        data["createdList"] = max(new, key=lambda item: item.get("id") or 0)
    logger.debug("Created custom list %r (seqNo=%s)", new_name, seq_no)
    return data


async def rename_custom_list(
    list_id: int, name: str, language: str = MC_API_DEFAULT_LANGUAGE
) -> dict:
    """Rename a custom list, keeping its current active flag.

    The default list (id 0) cannot be renamed.
    """
    if list_id == DEFAULT_LIST_ID:
        raise ValueError("The default list cannot be renamed.")
    new_name = (name or "").strip()
    if not new_name:
        raise ValueError("A list name is required.")
    if len(new_name) > MAX_LIST_NAME_LENGTH:
        raise ValueError(f"A list name can be at most {MAX_LIST_NAME_LENGTH} characters.")

    item = await _require_list(list_id, language)
    data = await _call_proxy_api(
        "api/v1/bookmarks/customList",
        method="PUT",
        language=language,
        payload=[{
            "listId": list_id,
            "name": new_name,
            # Mirror the web app: a list without the flag counts as active.
            "isActive": ("isActive" not in item) or bool(item.get("isActive")),
        }],
    )
    logger.debug("Renamed custom list %s to %r", list_id, new_name)
    return data


async def delete_custom_list(list_id: int, language: str = MC_API_DEFAULT_LANGUAGE) -> dict:
    """Delete a custom list.

    The recipes are not un-bookmarked: they stay in the default list, exactly
    as the web app's confirmation dialog says. An id that is not one of the
    account's lists raises ValueError (the server reports success for a list
    that was already deleted).
    """
    if list_id == DEFAULT_LIST_ID:
        raise ValueError("The default list cannot be deleted.")
    await _require_list(list_id, language)
    data = await _call_proxy_api(
        "api/v1/bookmarks/customList",
        method="DELETE",
        language=language,
        payload=[{"listId": list_id}],
    )
    logger.debug("Deleted custom list %s", list_id)
    return data


async def add_recipes_to_list(
    list_id: int, translation_ids: list[int], language: str = MC_API_DEFAULT_LANGUAGE
) -> dict:
    """Add one or more recipes to a custom list.

    ``translation_ids`` are the recipes' ``translationId`` (not the ``id`` of
    ``search_recipes``/``get_recipe``). Like the web app, each recipe is also
    kept in the default list, so a list is always a subset of the favourites.
    Adding a recipe that is already in the list is harmless.
    """
    if list_id == DEFAULT_LIST_ID:
        raise ValueError("Pick a custom list; the default list already holds every bookmark.")
    ids = [int(item) for item in translation_ids]
    if not ids:
        raise ValueError("At least one translationId is required.")
    await _require_list(list_id, language)

    items = [{"translationId": item} for item in ids]
    items += [{"translationId": item, "listId": list_id} for item in ids]
    data = await _call_proxy_api(
        "api/v2/bookmarks/recipe",
        method="POST",
        language=language,
        payload={"bookmarkItem": items},
    )
    logger.debug("Added %d recipe(s) to custom list %s", len(ids), list_id)
    return data


async def remove_recipes_from_list(
    list_id: int, translation_ids: list[int], language: str = MC_API_DEFAULT_LANGUAGE
) -> dict:
    """Remove one or more recipes from a list.

    For a custom list only the (recipe, list) pair is removed; the recipe stays
    bookmarked and in its other lists. Pass the default list id to un-bookmark
    the recipes entirely, which is what ``remove_favorite_recipe`` does.

    The server reports success even for an unknown list or a recipe that is not
    in it, so both are checked first and nothing is removed if either is wrong.
    """
    ids = [int(item) for item in translation_ids]
    if not ids:
        raise ValueError("At least one translationId is required.")
    if list_id != DEFAULT_LIST_ID:
        await _require_list(list_id, language)
    missing = sorted(set(ids) - await _list_member_ids(list_id, language))
    if missing:
        raise ValueError(
            f"Not in list {list_id}: translationId(s) {missing}; nothing was removed. "
            "list_recipes_in_list shows what the list holds."
        )

    if list_id == DEFAULT_LIST_ID:
        # Same as remove_favorite_recipe: drop the whole bookmark.
        items = [{"translationId": item, "isActive": False, "forceDelete": True} for item in ids]
    else:
        # No forceDelete here: with it the server deletes the whole bookmark,
        # un-bookmarking the recipe and dropping it from every other list too.
        items = [{"translationId": item, "listId": list_id, "isActive": False} for item in ids]
    data = await _call_proxy_api(
        "api/v2/bookmarks/recipe",
        method="PUT",
        language=language,
        payload={"bookmarkItem": items},
    )
    logger.debug("Removed %d recipe(s) from custom list %s", len(ids), list_id)
    return data


async def list_recipes_in_list(
    list_id: int,
    page: int = 1,
    page_size: int = 12,
    sort_field: str = "date",
    sort_direction: str = "DESC",
    language: str = MC_API_DEFAULT_LANGUAGE,
) -> dict:
    """List the recipes inside one list, with full recipe details.

    Works for the default list too (``list_id 0``), where it is the same view
    as ``list_favorite_recipes``. An unknown list id raises ValueError rather
    than looking like an empty list.
    """
    if list_id != DEFAULT_LIST_ID:
        await _require_list(list_id, language)
    return await _list_page(list_id, page, page_size, sort_field, sort_direction, language)


async def _list_page(
    list_id: int, page: int, page_size: int, sort_field: str, sort_direction: str, language: str
) -> dict:
    """One page of a list's recipes, without checking the list exists."""
    endpoint = (
        f"api/v2/bookmarks/recipe/details/page/{page}/size/{page_size}"
        f"?filters[listId]={list_id}"
        f"&sortBy[0][field]={sort_field}&sortBy[0][direction]={sort_direction}"
    )
    data = await _call_proxy_api(endpoint, method="GET", language=language)
    logger.debug(
        "Fetched %d recipe(s) from list %s (page %d/%s)",
        len((data.get("data") or {}).get("bookmarks") or []),
        list_id,
        page,
        (data.get("data") or {}).get("totalPage", page),
    )
    return data
