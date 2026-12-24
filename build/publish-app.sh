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
# An AgOpenWeb that draws the machines in 3D itself: with ours as well they would be there twice.
[ ! -e "$www/js/machines.js" ] ||
	{ echo "AgOpenWeb has its own 3D machines now: take build/agopenweb-aow-solid.js and the setting machines out" >&2; exit 1; }
# Machines that work together (docs/TOGETHER.md) draw on the map...
grep -q '^function drawCoverageEdgeSk(canvas)' "$www/js/map-layers.js" && grep -q '^  drawCoverageEdgeSk(canvas);' "$www/js/frame.js" &&
	grep -q '^  toolFootprintSk(canvas);' "$www/js/frame.js" && grep -q '^function w2s(e, n)' "$www/js/projection.js" &&
	grep -q '^  if (rp) { vehicleSk(canvas, rp);' "$www/js/frame.js" && grep -q '^function drawHitchSk(canvas)' "$www/js/map-draw.js" &&
	grep -q '^function vehicleSk(canvas, p)' "$www/js/map-draw.js" && grep -q '^function renderTool()' "$www/js/overlays.js" &&
	grep -q '^function renderPose()' "$www/js/overlays.js" && grep -q '^let scene ' "$www/js/core.js" && grep -q '^let tick ' "$www/js/core.js" && grep -q '^let config ' "$www/js/core.js" ||
	{ echo "AgOpenWeb draws its map in another way: look at build/agopenweb-aow-together.js" >&2; exit 1; }
cp "$here/agopenweb-aow-together.js" "$www/js/aow-together.js"
# The machines and the field with body in the tilted view.
for name in drawTramLinesSk drawHitchSk toolFootprintSk vehicleSk svennArrowSk drawGroundTextureSk buildScreenMatrix s2w pw w2s; do
	grep -qE "^function $name\(" "$www"/js/{map-draw,map-layers,projection}.js || { echo "AgOpenWeb has no $name any more: look at build/agopenweb-aow-solid.js" >&2; exit 1; }
done
grep -q '^let perspMInv ' "$www/js/core.js" && grep -q '^let pitch ' "$www/js/core.js" && grep -q 'SKP.sectionFill = ' "$www/js/skia-setup.js" &&
	grep -q '^  if (rp) { vehicleSk(canvas, rp); svennArrowSk(canvas, rp); }' "$www/js/frame.js" ||
	{ echo "AgOpenWeb draws its map in another way: look at build/agopenweb-aow-solid.js" >&2; exit 1; }
cp "$here/agopenweb-aow-solid.js" "$www/js/aow-solid.js"
# ...and share their worked area. Two lines of the program change, in this copy only.
wiring=$tmp/app/Shared/AgOpenWeb.RemoteWiring
mkdir "$wiring/Together" && cp "$here"/../together/*.cs "$wiring/Together/"
sed -i 's|<ICoverageMapService, CoverageMapService>()|<ICoverageMapService, AgOpenOS.Together.SharedCoverage>()|' "$wiring/BackendServices.cs"
sed -i 's|^\( *\)return new WebBackend { Server = server, ViewModel = vm };|\1AgOpenOS.Together.Together.Start(sp);\n&|' "$wiring/WebBackend.cs"
grep -q 'Together.SharedCoverage>()' "$wiring/BackendServices.cs" && grep -q 'Together.Together.Start(sp);' "$wiring/WebBackend.cs" &&
	grep -q 'readonly object _coverageLock' "$tmp/app/Shared/AgOpenWeb.Services/Coverage/CoverageMapService.cs" ||
	{ echo "AgOpenWeb is put together in another way: look at together/ and docs/TOGETHER.md" >&2; exit 1; }
sed -i 's|^\( *\)<script src="/js/frame.js"></script>|&\n\1<script src="/js/aow-language.js"></script>\n\1<script src="/js/aow-solid.js"></script>\n\1<script src="/js/aow-together.js"></script>|' "$www/index.html"
grep -q 'js/aow-together.js' "$www/index.html" || { echo "no place for the language script in index.html" >&2; exit 1; }

# The version the program shows stays that of its commit, without "-dirty".
printf '%s\n' '/Shared/AgOpenWeb.RemoteServer/wwwroot/js/aow-*.js' /Shared/AgOpenWeb.RemoteWiring/Together/ >>"$tmp/app/.git/info/exclude"
git -C "$tmp/app" update-index --assume-unchanged Shared/AgOpenWeb.RemoteServer/wwwroot/index.html \
	Shared/AgOpenWeb.RemoteWiring/BackendServices.cs Shared/AgOpenWeb.RemoteWiring/WebBackend.cs
test -z "$(git -C "$tmp/app" status --porcelain)"

# ReadyToRun: compiled ahead, so a slow processor has less to do at every start.
dotnet publish "$tmp/app/Platforms/AgOpenWeb.Desktop/AgOpenWeb.Desktop.csproj" -c Release -r linux-x64 \
	--self-contained true -p:DesktopOnly=true -p:PublishTrimmed=false -p:PublishSingleFile=false \
	-p:PublishReadyToRun=true -o "$out"
