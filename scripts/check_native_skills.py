"""Check complete public Skill packages against a published bohr artifact."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path, PurePosixPath
import re
import shlex
import subprocess
import tempfile
import threading
from urllib.parse import parse_qs, unquote, urlsplit

FENCES = re.compile(r"```[^\n]*\n.*?```", re.S)
LINKS = re.compile(r"\]\(([^)]+)\)")
HEADINGS = re.compile(r"^#{1,6} +(.+)$", re.M)
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def package_files(root):
    return sorted(str(p.relative_to(root).as_posix()) for p in root.rglob("*") if p.is_file())


def adapt_source(text, entry, file, lock, proxy_host=""):
    if proxy_host:
        text = text.replace(proxy_host, lock["public_proxy_host"])
    if file == "SKILL.md":
        old = "name: " + entry["guide"] + "\n"
        require(text.count(old) == 1, f"{entry['guide']}: source frontmatter name changed")
        new = "name: " + entry["name"] + "\ncompatibility: " + json.dumps(lock["compatibility"]) + "\n"
        text = text.replace(old, new, 1)
    if file == "agents/openai.yaml":
        text = text.replace("$" + entry["guide"], "$" + entry["name"])
    for patch in lock.get("patches", []):
        if patch["guide"] == entry["guide"] and patch["path"] == file:
            require(text.count(patch["old"]) == 1, f"{entry['guide']}/{file}: source correction no longer matches")
            text = text.replace(patch["old"], patch["new"], 1)
    if file == "references/sandbox/network.md":
        text = lock["proxy_notice"] + text
    return text


def anchors(text):
    result = set(re.findall(r'<a id="([^"]+)"', text))
    counts = {}
    for heading in HEADINGS.findall(FENCES.sub("", text)):
        slug = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        count = counts.get(slug, 0)
        counts[slug] = count + 1
        result.add(slug if not count else f"{slug}-{count}")
    return result


def check_links(root):
    for file in root.rglob("*.md"):
        for target in LINKS.findall(FENCES.sub("", file.read_text())):
            if any(c in target for c in "{}<>"):
                continue
            target = target.split()[0]
            url = urlsplit(target)
            if url.scheme or url.netloc:
                continue
            destination = (file.parent / unquote(url.path)).resolve() if url.path else file.resolve()
            require(destination.is_relative_to(root.resolve()), f"{file}: link escapes package: {target}")
            require(destination.is_file(), f"{file}: missing local link: {target}")
            if url.fragment:
                require(unquote(url.fragment) in anchors(destination.read_text()), f"{file}: missing anchor: {target}")


def agent_fields(text):
    result = {}
    for key, value in re.findall(r"^  ([a-z_]+): (.+)$", text, re.M):
        result[key] = json.loads(value)
    require(set(result) == {"display_name", "short_description", "default_prompt"}, "incomplete agent interface metadata")
    require(all(isinstance(v, str) and v for v in result.values()), "empty agent interface field")
    return result


def bash_help_arguments(text):
    """Yield help-only argv for concrete bohr examples, never shell commands."""
    for block in re.finditer(r"```(?:bash|sh|shell)\n(.*?)```", text, re.S):
        body = re.sub(r"\\\n[ \t]*", " ", block.group(1))
        pending = ""
        for line in body.splitlines():
            if pending:
                pending += "\n" + line
            else:
                line = line.strip().removeprefix("$ ")
                if not line.startswith("bohr "):
                    continue
                pending = line
            # Routing notation is not an executable command example.
            if re.match(r"bohr(?: [a-z][a-z0-9-]*)* <(?:subcommand|command)>", pending):
                pending = ""
                continue
            line = re.sub(r"<[^>\n]+>", "1", pending)
            line = re.sub(r"\$\{[A-Za-z_][A-Za-z0-9_]*\}|\$[A-Za-z_][A-Za-z0-9_]*", "1", line)
            lexer = shlex.shlex(line, posix=True, punctuation_chars=";&|<>")
            lexer.whitespace_split = True
            try:
                tokens = list(lexer)
            except ValueError as error:
                if str(error) == "No closing quotation":
                    continue
                raise
            pending = ""
            arguments = []
            for token in tokens:
                if token == "--" or (token and all(c in ";&|<>" for c in token)):
                    break
                if token.split("=", 1)[0] in ("--help", "-h"):
                    continue
                arguments.append(token)
            require(arguments and arguments[0] == "bohr", "invalid bohr example")
            # These pinned native commands use Cobra's interspersed flag
            # parsing. Put help after the intact command path, after removing
            # its overrides and the remote delimiter/argv. A missing string
            # flag value may consume one help token, so force a second one.
            yield (*arguments[1:], "--help", "--help")
        require(not pending, "unterminated quoted bohr example")


def check_documented_commands(repo, cli, files):
    # A CLI that ignores tokens after --help would make this check vacuous.
    require("Usage:" in cli.text("image", "list", "--page", "1", "--help"), "published CLI did not resolve the positive help control")
    missing_value = next(bash_help_arguments("```bash\nbohr image list --type\n```\n"))
    require("Usage:" in cli.text(*missing_value), "missing flag value consumed the help guard")
    for invalid in (("image", "not-a-bohr-command", "--help"), ("image", "list", "--not-a-bohr-flag", "--help")):
        try:
            cli.text(*invalid)
        except AssertionError:
            pass
        else:
            raise AssertionError("published CLI help did not reject invalid command/flag tokens")
    examples = {}
    count = 0
    for file in files:
        for arguments in bash_help_arguments(file.read_text()):
            examples.setdefault(arguments, str(file.relative_to(repo)))
            count += 1
    require(examples, "no documented Bash commands were checked")
    failures = []
    with tempfile.TemporaryDirectory(prefix="bohr-example-help-") as directory:
        # Node 24's npm launcher reads --env-file even before CLI help. Supply
        # the example prerequisite in an isolated cwd without setting values.
        Path(directory, "process.env").write_text("# Controlled CLI example fixture\n")
        help_cli = CLI(cli.binary, cli.env, Path(directory))
        for arguments, file in examples.items():
            try:
                help_text = help_cli.text(*arguments)
            except AssertionError as error:
                failures.append(f"{file}: {error}")
                continue
            if "Usage:" not in help_text:
                failures.append(f"{file}: expected help only for {arguments}")
    require(not failures, f"{len(failures)} documented command checks failed:\n" + "\n\n".join(failures[:12]))
    print(f"Verified {count} documented Bash examples ({len(examples)} distinct help-only invocations) against {cli.text('--version').strip()}.")


def check_corrected_contracts(cli):
    def preview(*args):
        data = cli.data(*args, "--dry-run", "-o", "json")
        require(data.get("dry_run") is True, "command contract check unexpectedly executed")
        return data["operations"]

    listing = preview("image", "list")[0]
    require(listing["params"]["page"] == "1" and listing["params"]["pageSize"] == "100", "image list defaults changed")
    listing = preview("image", "list", "--page", "2", "--size", "50")[0]
    require(listing["params"]["page"] == "2" and listing["params"]["pageSize"] == "50", "image list dropped pagination")
    for args, mode in ((("image", "search", "lammps cuda"), "capability"), (("image", "search", "DeePMD", "--by-name"), "name"), (("image", "search", "--framework", "tensorflow"), "capability")):
        query = parse_qs(urlsplit(preview(*args)[0]["path"]).query)
        require(query["search"] == [mode], "image search mode changed")
    require(preview("image", "packages", "123")[0]["path"] == "/openapi/v4/images/123/packages", "image package ID route changed")
    ref = "registry.example.com/research:v1"
    require(parse_qs(urlsplit(preview("image", "packages", "--image", ref)[0]["path"]).query)["image"] == [ref], "image package reference route changed")
    first = preview("file", "list", "share/experiment", "--project-id", "1234", "--limit", "50")[0]["body"]
    second = preview("file", "list", "share/experiment", "--project-id", "1234", "--limit", "50", "--next-token", "cursor-check")[0]["body"]
    require(second.pop("nextToken") == "cursor-check" and first == second and first["maxObjects"] == 50 and first["projectId"] == 1234, "file cursor changed the listing scope")
    require(preview("dataset", "permission", "123")[0]["path"] == "/openapi/v4/ds/123/permission", "dataset permission read route changed")
    for action in ("share", "unshare"):
        operations = preview("dataset", action, "123", "--user", "456", "--project", "789")
        require([item["method"] for item in operations] == ["GET", "GET", "POST", "GET", "PUT", "GET"], "dataset access no longer reads/merges/verifies permissions")
    whole = preview("wiki", "tools", "search", "molecular dynamics")[0]["body"]["keywords"]
    split = preview("wiki", "tools", "search", "molecular", "dynamics")[0]["body"]["keywords"]
    require(whole == {"molecular dynamics": 1} and split == {"molecular": 1, "dynamics": 1}, "tools argv-to-keyword weights changed")
    with tempfile.TemporaryDirectory(prefix="bohr-ti-preview-") as directory:
        operations = preview("sandbox", "files", "write", "--ti", "--session-id", "audit-session", "--source", directory, "default--preview-abc12", "/bohr-workspace/input")
        require([item["method"] for item in operations] == ["GET", "UPLOAD"], "TI upload dry-run support changed")
    print("Verified corrected image, cursor, dataset access, tool-weight and TI-upload contracts with offline previews; no business request was made.")


class CLI:
    def __init__(self, binary, env, repo):
        self.binary, self.env, self.repo = binary, env, repo

    def text(self, *args):
        result = subprocess.run([self.binary, *args], cwd=self.repo, env=self.env, text=True, capture_output=True, timeout=30)
        require(result.returncode == 0, f"bohr {' '.join(args)} exited {result.returncode}: {result.stderr}\n{result.stdout[:4000]}")
        return result.stdout

    def data(self, *args):
        result = json.loads(self.text(*args))
        require(result.get("ok") is True, f"bohr {' '.join(args)} did not return a success envelope")
        return result["data"]

    def tree(self, entry, version):
        guide = entry["guide"]
        pending, directories, files = [""], set(), {}
        while pending:
            directory = pending.pop()
            require(directory not in directories, f"{guide}: repeated source directory")
            directories.add(directory)
            location = guide + ("/" + directory if directory else "")
            listing = self.data("guide", "list", location, "-o", "json")
            require(listing.get("path") == location, f"{guide}: incorrect source listing")
            for item in listing["items"]:
                prefix = guide + "/"
                require(item["path"].startswith(prefix), f"{guide}: source path outside guide")
                path = item["path"][len(prefix):]
                require(path and ".." not in PurePosixPath(path).parts and not path.startswith("/"), f"{guide}: invalid source path")
                if item["is_dir"]:
                    pending.append(path)
                    continue
                require(path not in files, f"{guide}: duplicate source file")
                data = self.data("guide", "read", guide, path, "-o", "json")
                require((data["name"], data["version"], data["path"]) == (guide, version, path), f"{guide}/{path}: source identity/version mismatch")
                files[path] = data["content"]
            require(len(files) + len(directories) < 10000, "source tree exceeds the supported package size")
        require("SKILL.md" in files and any(p.startswith("references/") for p in files), f"{guide}: missing native main/reference files")
        explicit = self.data("guide", "read", guide, "-o", "json")
        default = self.data("guide", "read", guide)
        require(explicit == default, f"{guide}: default non-interactive output differs from JSON")
        require(explicit["content"] == files["SKILL.md"], f"{guide}: default guide file differs")
        return files


def recipe_arguments(text, command):
    for arguments in bash_help_arguments(text):
        if arguments[:len(command)] == tuple(command):
            return list(arguments[:-2])
    raise AssertionError(f"missing documented recipe: bohr {' '.join(command)}")


def check_resource_recipes(repo, cli):
    requests = []
    class Resources(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append((self.command, self.path))
            if self.path != "/openapi/v4/node/resources":
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"code": 0, "data": {"cpuList": [{"label": "1", "value": 388}], "gpuList": []}}).encode())

        def do_POST(self):
            requests.append((self.command, self.path))
            self.send_error(405)

        def log_message(self, *args):
            pass

    with tempfile.TemporaryDirectory(prefix="bohr-resource-recipes-") as directory, ThreadingHTTPServer(("127.0.0.1", 0), Resources) as server:
        fixture = Path(directory)
        (fixture / "input").mkdir()
        (fixture / "input/run.py").write_text("print('offline recipe')\n")
        job = (repo / "en/bohrium-job/SKILL.md").read_text()
        (fixture / "job.json").write_text(re.search(r"```json\n(.*?)\n```", job, re.S).group(1))
        env = dict(cli.env, BOHR_OPENAPI_HOST=f"http://127.0.0.1:{server.server_port}", BOHR_ACCESS_KEY="offline-recipe")
        preview_cli = CLI(cli.binary, env, fixture)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            for name, command, path in (("node", ("node", "create"), "/openapi/v4/node/add"), ("job", ("job", "submit"), "/openapi/v4/job/add"), ("project", ("project", "create"), "/openapi/v4/project/create")):
                text = (repo / "en" / f"bohrium-{name}" / "SKILL.md").read_text()
                args = recipe_arguments(text, command)
                data = preview_cli.data(*args, "--dry-run", "-o", "json")
                require(data.get("dry_run") is True, f"{name}: documented recipe unexpectedly executed")
                operation = next(item for item in data["operations"] if item["path"] == path)
                require(operation["method"] == "POST", f"{name}: wrong request method")
                body = operation["body"]
                if name == "node":
                    require(body["skuId"] == 388 and body["diskSize"] == 40 and body["projectId"] == 1, "node recipe lost SKU, disk or project")
                elif name == "job":
                    require(body["projectId"] == 1 and body["outFiles"] == ["result.csv"] and body["logFiles"] == ["run.log"], "job recipe lost project or output/log collection")
                else:
                    require(body["name"] == "research-project", "project recipe lost its name")
            require(requests == [("GET", "/openapi/v4/node/resources")], f"unexpected recipe HTTP requests: {requests}")
        finally:
            server.shutdown()
            worker.join(timeout=5)
    print("Verified actual Node, Job and Project document recipes with offline dry-runs; only the local node catalog fixture was read.")


def check_workflow_previews(repo, cli):
    # Exercise the documented config-to-request boundary with the published
    # binary, without submitting a job or uploading any input.
    body = (repo / "en/bohrium-job/SKILL.md").read_text()
    config = json.loads(re.search(r"```json\n(.*?)\n```", body, re.S).group(1))
    with tempfile.TemporaryDirectory(prefix="bohr-workflow-preview-") as directory:
        fixture = Path(directory)
        config_path = fixture / "job.json"
        config_path.write_text(json.dumps(config))
        inputs = fixture / "input"
        inputs.mkdir()
        (inputs / "run.py").write_text("print('offline preview input')\n")
        preview = cli.data(
            "job", "submit", "-i", str(config_path), "--project-id", "1234",
            "--job-name", "analysis", "--image-address", "registry.example.com/research:v1",
            "--machine-type", "preview-machine", "--command", "python run.py > run.log 2>&1",
            "--input-directory", str(inputs), "--result-path", "/personal/results",
            "--dry-run", "-o", "json",
        )
        require(preview.get("dry_run") is True, "job recipe unexpectedly executed")
        operations = preview["operations"]
        request = next(item["body"] for item in operations if item["path"] == "/openapi/v4/job/add")
        require(request["outFiles"] == ["result.csv"] and request["logFiles"] == ["run.log"], "job recipe dropped its output/log collection contract")
        require(request["downloadPath"] == "/personal/results/" and request["projectId"] == 1234, "job recipe lost remote result/project scope")
        require(any(item["method"] == "UPLOAD" and item["path"] == str(inputs) for item in operations), "job recipe did not preserve its explicit input tree")

    # Take the actual argv example from the guide so putting CLI flags after
    # the remote delimiter becomes an observable regression.
    sandbox = (repo / "en/bohrium-sandbox/SKILL.md").read_text()
    line = next(line for line in sandbox.splitlines() if line.startswith("bohr sandbox exec <sandbox_id> -o json -- "))
    args = shlex.split(line.replace("<sandbox_id>", "default--preview-abc12"))[1:]
    delimiter = args.index("--")
    args.insert(delimiter, "--dry-run")
    preview = cli.data(*args)
    require(preview.get("dry_run") is True, "sandbox recipe unexpectedly executed")
    request = preview["operations"][0]["body"]
    require("/tmp/run.py" in request["command"] and "json" not in request["command"] and "-o" not in request["command"], "sandbox recipe passed local output flags to the remote script")
    require(request["background"] is False, "sandbox recipe unexpectedly launches background work")
    print("Verified documented Job output collection and Sandbox argv handoffs with offline published-CLI previews.")


def check_packages(repo, lock, cli):
    version = cli.text("--version").strip()
    require(version == "bohr version " + lock["version"], f"wrong CLI version: {version}")
    require(lock["package"] == "@dptech-corp/bohr-cli", "unexpected source package")
    require(lock["skills"], "empty source selection")
    expected_names = {entry["name"] for entry in lock["skills"]}
    require(len(expected_names) == len(lock["skills"]), "duplicate source selection")
    for lang in ("en", "zh", "skills"):
        names = {p.name for p in (repo / lang).iterdir() if p.is_dir() and p.name.startswith("bohrium-")}
        require(names == expected_names | ({"bohrium-setup"} if lang == "skills" else set()), f"{lang}: public Skill names differ from source selection")
    total = 0
    for entry in lock["skills"]:
        name, guide = entry["name"], entry["guide"]
        require(NAME.fullmatch(name) and len(name) <= 64 and NAME.fullmatch(guide), "invalid Skill identity")
        source = cli.tree(entry, lock["version"])
        require(sorted(source) == entry["files"], f"{name}: published source inventory changed")
        proxy_host = ""
        network = source.get("references/sandbox/network.md")
        if network:
            match = re.search(r"http://([^/\s:]+):3128", network)
            require(match is not None, "source proxy documentation changed")
            proxy_host = match.group(1)
        for lang in ("en", "zh", "skills"):
            root = repo / lang / name
            require(package_files(root) == sorted(source), f"{lang}/{name}: missing or extra package files")
            for file, content in source.items():
                expected = adapt_source(content, entry, file, lock, proxy_host)
                actual = (root / file).read_text()
                if lang in ("en", "skills") or file not in ("SKILL.md", "agents/openai.yaml"):
                    require(actual == expected, f"{lang}/{name}/{file}: differs from native source/adaptations")
                if file == "SKILL.md":
                    require(re.search(r"^name: " + re.escape(name) + r"$", actual, re.M), f"{lang}/{name}: frontmatter identity mismatch")
                if file == "agents/openai.yaml":
                    fields = agent_fields(actual)
                    require("$" + name in fields["default_prompt"], f"{lang}/{name}: agent prompt uses the wrong Skill")
                if proxy_host:
                    require(proxy_host not in actual, f"{lang}/{name}: environment-specific proxy host leaked")
            check_links(root)
        en = (repo / "en" / name / "SKILL.md").read_text()
        zh = (repo / "zh" / name / "SKILL.md").read_text()
        require(re.search(r"[\u4e00-\u9fff]", zh), f"{name}: Chinese main document was not localized")
        require(FENCES.findall(en) == FENCES.findall(zh), f"{name}: Chinese command examples differ from native English")
        require(len(HEADINGS.findall(en)) == len(HEADINGS.findall(zh)), f"{name}: Chinese workflow sections are missing")
        cli.text(*entry["command"].split()[1:], "--help")
        total += len(source)
    guardrails = {
        "bohrium-paper-search": ["--page", "--size", "BILLING_INSUFFICIENT", "--payment-source photon", "--payment-source balance", "0.05", "0.50"],
        "bohrium-pdf-parser": ["data.token", "undefined", "processing", "success", "PARSE_FAILED", "--return-half", "proc_page", "total_page"],
        "bohrium-sandbox": ["--create-request-id", "sandbox_create_outcome_uncertain", "--wenyon-mode", "--commit", "--discard", "produced_version", "data.ready", "capabilities.dynamic_adjustment.available=true", 'REQUEST_ID="$(uuidgen)"', '--request-id "$REQUEST_ID"'],
    }
    for lang in ("en", "zh", "skills"):
        for name, tokens in guardrails.items():
            body = (repo / lang / name / "SKILL.md").read_text()
            require(all(token in body for token in tokens), f"{lang}/{name}: native workflow boundary missing")
    for name in ("bohrium-paper-search", "bohrium-sandbox"):
        with tempfile.TemporaryDirectory(prefix="bohr-native-install-") as project:
            receipt = cli.data("skills", "local", "install", str(repo / "en" / name), "--target", "codex", "--project-dir", project, "-o", "json")
            installed = Path(project) / ".agents" / "skills" / name
            original = repo / "en" / name
            require(receipt.get("path") == str(installed), f"{name}: installer receipt destination mismatch")
            require(package_files(installed) == package_files(original), f"{name}: published installer dropped resources")
            for file in package_files(original):
                require((installed / file).read_bytes() == (original / file).read_bytes(), f"{name}/{file}: installed bytes changed")
    for command in ("search", "patent"):
        words = ["--word", "pagination", "--word", "contract check"] if command == "search" else []
        previews = [cli.data("paper", command, "pagination contract check", *words, "--page", page, "--size", "3", "--type", "0", "--dry-run", "-o", "json") for page in ("1", "2")]
        require(all(item.get("dry_run") is True and len(item["operations"]) == 1 for item in previews), "paper dry-run contract changed")
        first, second = [item["operations"][0] for item in previews]
        require(first == second and first["body"]["pageSize"] == 3, f"{command}: page forwarding changed; review the documented limitation")
        require(not first.get("params") and "page" not in first["body"], f"{command}: documented page limitation changed")
        if command == "search":
            require(first["body"]["question"] == "pagination contract check" and first["body"]["words"] == ["pagination", "contract check"], "paper search lost question or ordered keywords")
    print("Confirmed paper/patent pages are still not forwarded and paper question/keywords remain intact; no gateway call was made.")
    help_text = cli.text("sandbox", "create", "--help")
    require(all(flag in help_text for flag in ("--wenyon-mode", "--wenyon-version", "--wenyon-user-token-env")), "published CLI lacks documented instance-mount flags")
    delete_help = cli.text("sandbox", "delete", "--help")
    require("--commit" in delete_help and "--discard" in delete_help, "published CLI lacks documented settlement flags")
    check_workflow_previews(repo, cli)
    check_resource_recipes(repo, cli)
    check_corrected_contracts(cli)
    print(f"Verified {len(lock['skills'])} native Skills, {total} source files per language, local links, localized examples, metadata, command help, and complete isolated installs.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", required=True)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    lock = json.loads((repo / "cli-skills.lock.json").read_text())
    with tempfile.TemporaryDirectory(prefix="bohr-native-config-") as config:
        env = os.environ.copy()
        env.update({"HOME": config, "BOHR_CONFIG_DIR": config, "DSH_HOME": str(Path(config) / ".dsh"), "BOHR_ACCESS_KEY": "", "BOHR_OPENAPI_HOST": "http://127.0.0.1:9"})
        source = CLI(str(Path(args.cli).absolute()), env, repo)
        check_packages(repo, lock, source)
        files = [file for lang in ("en", "zh", "skills") for file in sorted((repo / lang).rglob("*.md"))]
        files += [repo / "README.md", repo / "README_EN.md", repo / "docs/cli.md"]
        check_documented_commands(repo, source, files)


if __name__ == "__main__":
    main()
