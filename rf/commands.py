import click
from frappe.commands import get_site, pass_context


@click.command("rf-files-backup")
@click.option(
	"--max-hours", type=float, default=0, show_default=True, help="Stop after N hours, 0 = no limit"
)
@click.option(
	"--parallel", is_flag=True, help="Don't wait for other sites on this bench (skip the bench lock)"
)
@click.option("--dry-run", is_flag=True, help="Only show what would be uploaded or deleted")
@pass_context
def rf_files_backup(context, max_hours, parallel, dry_run):
	"""Run the files backup of a site now (use this for the first, large upload)."""
	import frappe

	from rf.files_backup import run_backup

	site = get_site(context)
	frappe.init(site=site)
	frappe.connect()
	try:
		result = run_backup(
			trigger="cli", ignore_bench_lock=parallel, max_hours=max_hours, dry_run=dry_run, echo=click.echo
		)
	finally:
		frappe.destroy()
	click.echo(f"{site}: {result}")
	if result.get("status") not in ("Success", "Dry run: Success"):
		raise SystemExit(1)


@click.command("rf-files-restore")
@click.argument("target")
@click.option("--kind", type=click.Choice(["both", "public", "private"]), default="both", show_default=True)
@click.option("--include", help="rclone filter, e.g. 'Invoice-0042*' or '/2026-11/**'")
@click.option(
	"--at", help="State at a past moment, e.g. '2026-11-20 10:00:00' or '3d' (within the keep days)"
)
@pass_context
def rf_files_restore(context, target, kind, include, at):
	"""Download a site's backed-up files into TARGET (a new, empty folder)."""
	import frappe

	from rf.files_backup import restore

	site = get_site(context)
	frappe.init(site=site)
	frappe.connect()
	try:
		results = restore(target, kind=kind, include=include, at=at, echo=click.echo)
	finally:
		frappe.destroy()
	click.echo(f"{site}: rclone exit codes {results}")
	if any(results.values()):
		raise SystemExit(1)


commands = [rf_files_backup, rf_files_restore]
