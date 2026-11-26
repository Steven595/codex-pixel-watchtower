"""Package the local VS Code companion, then install through VS Code's CLI."""

from pathlib import Path
import json
import shutil
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parent


def package_bridge():
    source = ROOT / "vscode_bridge"
    version = json.loads((source / "package.json").read_text(encoding="utf8"))["version"]
    output = ROOT / "assets" / f"codex-pixel-bridge-{version}.vsix"
    manifest = f"""<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
 <Metadata><Identity Language="en-US" Id="codex-pixel-bridge" Version="{version}" Publisher="local-watchtower"/>
 <DisplayName>Codex Pixel Watchtower Bridge</DisplayName>
 <Description xml:space="preserve">Local Codex messaging bridge</Description>
 <Categories>Other</Categories><Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="^1.95.0"/>
 <Property Id="Microsoft.VisualStudio.Code.ExtensionKind" Value="ui"/></Properties></Metadata>
 <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation>
 <Dependencies/><Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json"
 Addressable="true"/></Assets></PackageManifest>"""
    types = """<?xml version="1.0" encoding="utf-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="json" ContentType="application/json"/>
 <Default Extension="js" ContentType="application/javascript"/>
 <Default Extension="vsixmanifest" ContentType="text/xml"/></Types>"""
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("extension.vsixmanifest", manifest)
        archive.writestr("[Content_Types].xml", types)
        for file in source.iterdir():
            if file.suffix in (".js", ".json") and not file.name.startswith("test"):
                archive.write(file, "extension/" + file.name)
    return output


if __name__ == "__main__":
    cli = shutil.which("code")
    if not cli:
        raise SystemExit("VS Code CLI not found")
    result = subprocess.run([cli, "--install-extension", str(package_bridge()), "--force"])
    raise SystemExit(result.returncode)
