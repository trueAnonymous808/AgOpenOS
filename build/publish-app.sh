#!/bin/bash
# Build AgOpenWeb for the image:  build/publish-app.sh <AgOpenWeb checkout> <output directory>
# Needs the .NET 10 SDK. Works on a copy of what is committed there; the checkout itself stays as it is.
set -euo pipefail
src=$(cd "$1" && pwd) out=$(mkdir -p "$2" && cd "$2" && pwd) here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d); trap 'rm -rf "${tmp:?}"' EXIT
git clone -q "file://$src" "$tmp/app"

# The page's side of "one language for the program and the system".
www=$tmp/app/Shared/AgOpenWeb.RemoteServer/wwwroot
grep -q 'a.currentLanguage' "$www/js/core.js" && grep -q "app.setLanguage|" "$www/js/app-menu.js" &&
	grep -q '^const transport = ' "$www/js/core.js" && grep -q '^let appInfo ' "$www/js/core.js" ||
	{ echo "AgOpenWeb's page has changed: look at build/agopenweb-aow-language.js" >&2; exit 1; }
# "Before work" reads these from the page's state.
for name in simEnabled gpsLost fixQuality fixText sats autoSteerConf autoSteerOk machineConf machineOk imuConf imuOk ntripEnabled ntripConnected ntripSession; do
	grep -q "^            .*\b$name\b.*,$" "$www/transport.js" || { echo "AgOpenWeb's state has no $name any more: look at build/agopenweb-aow-language.js" >&2; exit 1; }
done
grep -q '^let statusBar ' "$www/js/core.js" && grep -q '^let connState ' "$www/js/core.js" || { echo "AgOpenWeb's page keeps its state elsewhere: look at build/agopenweb-aow-language.js" >&2; exit 1; }
cp "$here/agopenweb-aow-language.js" "$www/js/aow-language.js"
sed -i 's|^\( *\)<script src="/js/frame.js"></script>|&\n\1<script src="/js/aow-language.js"></script>|' "$www/index.html"
grep -q 'js/aow-language.js' "$www/index.html" || { echo "no place for the language script in index.html" >&2; exit 1; }

# The version the program shows stays that of its commit, without "-dirty".
echo /Shared/AgOpenWeb.RemoteServer/wwwroot/js/aow-language.js >>"$tmp/app/.git/info/exclude"
git -C "$tmp/app" update-index --assume-unchanged Shared/AgOpenWeb.RemoteServer/wwwroot/index.html

# ReadyToRun: compiled ahead, so a slow processor has less to do at every start.
dotnet publish "$tmp/app/Platforms/AgOpenWeb.Desktop/AgOpenWeb.Desktop.csproj" -c Release -r linux-x64 \
	--self-contained true -p:DesktopOnly=true -p:PublishTrimmed=false -p:PublishSingleFile=false \
	-p:PublishReadyToRun=true -o "$out"
