"""PDM access-control commands."""

from __future__ import annotations

from typing import Annotated, Any, Optional

import typer

from ._bridge import _format_options, _run_request

access_app = typer.Typer(name="access", help="Users, ACL, TFA.", no_args_is_help=True)
access_user_app = typer.Typer(name="user", help="User accounts.", no_args_is_help=True)
access_acl_app = typer.Typer(name="acl", help="Access control entries.", no_args_is_help=True)
access_tfa_app = typer.Typer(name="tfa", help="Two-factor auth.", no_args_is_help=True)

access_app.add_typer(access_user_app, name="user")
access_app.add_typer(access_acl_app, name="acl")
access_app.add_typer(access_tfa_app, name="tfa")


# ---------------------------------------------------------------------------
# Access (users / acl / tfa)
# ---------------------------------------------------------------------------


@access_user_app.command("list")
def user_list(
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List PDM users."""
    _run_request(
        "GET",
        "/access/users",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@access_user_app.command("create")
def user_create(
    userid: Annotated[str, typer.Argument(help="user@realm")],
    comment: Annotated[Optional[str], typer.Option("--comment")] = None,
    email: Annotated[Optional[str], typer.Option("--email")] = None,
    enable: Annotated[Optional[bool], typer.Option("--enable/--disable")] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Create a PDM user."""
    params: dict[str, Any] = {"userid": userid}
    if comment is not None:
        params["comment"] = comment
    if email is not None:
        params["email"] = email
    if enable is not None:
        params["enable"] = enable
    _run_request(
        "POST",
        "/access/users",
        params=params,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@access_user_app.command("update")
def user_update(
    userid: Annotated[str, typer.Argument()],
    comment: Annotated[Optional[str], typer.Option("--comment")] = None,
    email: Annotated[Optional[str], typer.Option("--email")] = None,
    enable: Annotated[Optional[bool], typer.Option("--enable/--disable")] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Update a PDM user."""
    params: dict[str, Any] = {}
    if comment is not None:
        params["comment"] = comment
    if email is not None:
        params["email"] = email
    if enable is not None:
        params["enable"] = enable
    _run_request(
        "PUT",
        f"/access/users/{userid}",
        params=params or None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@access_user_app.command("delete")
def user_delete(
    userid: Annotated[str, typer.Argument()],
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Delete a PDM user."""
    _run_request(
        "DELETE",
        f"/access/users/{userid}",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@access_user_app.command("passwd")
def user_passwd(
    userid: Annotated[str, typer.Argument()],
    password: Annotated[str, typer.Option("--password", prompt=True, hide_input=True)],
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Change the password of a PDM user."""
    _run_request(
        "PUT",
        "/access/password",
        params={"userid": userid, "password": password},
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@access_acl_app.command("list")
def acl_list(
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List ACL entries."""
    _run_request(
        "GET",
        "/access/acl",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@access_acl_app.command("update")
def acl_update(
    path: Annotated[str, typer.Option("--path")],
    roles: Annotated[str, typer.Option("--roles")],
    users: Annotated[Optional[str], typer.Option("--users")] = None,
    groups: Annotated[Optional[str], typer.Option("--groups")] = None,
    propagate: Annotated[Optional[bool], typer.Option("--propagate/--no-propagate")] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Add or update an ACL entry."""
    params: dict[str, Any] = {"path": path, "roles": roles}
    if users is not None:
        params["users"] = users
    if groups is not None:
        params["groups"] = groups
    if propagate is not None:
        params["propagate"] = propagate
    _run_request(
        "PUT",
        "/access/acl",
        params=params,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@access_acl_app.command("delete")
def acl_delete(
    path: Annotated[str, typer.Option("--path")],
    roles: Annotated[str, typer.Option("--roles")],
    users: Annotated[Optional[str], typer.Option("--users")] = None,
    groups: Annotated[Optional[str], typer.Option("--groups")] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Remove an ACL entry."""
    params: dict[str, Any] = {"path": path, "roles": roles, "delete": 1}
    if users is not None:
        params["users"] = users
    if groups is not None:
        params["groups"] = groups
    _run_request(
        "PUT",
        "/access/acl",
        params=params,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@access_tfa_app.command("list")
def tfa_list(
    userid: Annotated[str, typer.Argument()],
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """List TFA factors for a user."""
    _run_request(
        "GET",
        f"/access/tfa/{userid}",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@access_tfa_app.command("add")
def tfa_add(
    userid: Annotated[str, typer.Argument()],
    type: Annotated[str, typer.Option("--type", help="totp, webauthn, recovery, …")],
    description: Annotated[Optional[str], typer.Option("--description")] = None,
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Add a TFA factor to a user."""
    params: dict[str, Any] = {"type": type}
    if description is not None:
        params["description"] = description
    _run_request(
        "POST",
        f"/access/tfa/{userid}",
        params=params,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )


@access_tfa_app.command("delete")
def tfa_delete(
    userid: Annotated[str, typer.Argument()],
    tfa_id: Annotated[str, typer.Argument()],
    output: Annotated[Optional[str], typer.Option("--output", "-o")] = None,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    yaml_output: Annotated[bool, typer.Option("--yaml")] = False,
    markdown_output: Annotated[bool, typer.Option("--markdown")] = False,
) -> None:
    """Remove a TFA factor."""
    _run_request(
        "DELETE",
        f"/access/tfa/{userid}/{tfa_id}",
        params=None,
        **_format_options(output, json_output, yaml_output, markdown_output),
    )
