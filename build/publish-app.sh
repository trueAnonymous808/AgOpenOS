#!/bin/bash
# Build AgOpenWeb for the image:  build/publish-app.sh <AgOpenWeb checkout> <output directory> [<AgOpenAI checkout>]
# Needs the .NET 10 SDK. Works on a copy of what is committed there; the checkout itself stays as it is.
set -euo pipefail
src=$(cd "$1" && pwd) out=$(mkdir -p "$2" && cd "$2" && pwd) here=$(cd "$(dirname "$0")" && pwd) ask=${3:+$(cd "$3" && pwd)}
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
grep -q '^let lastTick ' "$www/js/core.js" && grep -q '^function renderSkia(canvas, rp)' "$www/js/frame.js" || { echo "AgOpenWeb draws its map in another way: look at build/agopenweb-aow-language.js" >&2; exit 1; }
# "Why does it not steer?" reads these.
for name in autoSteer autoSteerAvail moduleNotSteering; do
	grep -q "\b$name\( =\|:\) !!u8()" "$www/transport.js" || { echo "AgOpenWeb's state has no $name any more: look at build/agopenweb-aow-language.js" >&2; exit 1; }
done
grep -q '^let iHoldControl ' "$www/js/core.js" && grep -rq '^function hostText(msg)' "$www/js" || { echo "AgOpenWeb's page keeps its state elsewhere: look at build/agopenweb-aow-language.js" >&2; exit 1; }
# "Is the tractor's steering in order?" and "What did the steering learn today?" read these.
for name in autoTune tuneLog tuneHeld tractorChecks; do
	grep -q "\b$name: " "$www/transport.js" || { echo "AgOpenWeb's settings have no $name any more: look at build/agopenweb-aow-language.js" >&2; exit 1; }
done
grep -q '^let config ' "$www/js/core.js" && grep -q '^function isMetric()' "$www/js/core.js" || { echo "AgOpenWeb's page keeps its settings elsewhere: look at build/agopenweb-aow-language.js" >&2; exit 1; }
# "Why does it weave?" reads these, and sets five of them when the driver touches the button for it.
for name in crossTrackError chartSetSteer chartActualSteer chartPwm chartImuHeading chartGpsHeading roll fix; do
	grep -Eq "(const|,) $name = (f32|u8)\(\)" "$www/transport.js" || { echo "AgOpenWeb's state has no $name any more: look at build/agopenweb-aow-language.js" >&2; exit 1; }
done
for name in executing passNumber; do
	grep -q "op\.$name = " "$www/transport.js" || { echo "AgOpenWeb's state has no $name any more: look at build/agopenweb-aow-language.js" >&2; exit 1; }
done
for name in proportionalGain minPwm maxPwm steerResponseHold integralGain wheelbase learntOffset learntDeadTime learntTurnRate learntCentreCm steerMethod; do
	grep -Eq "\b$name: (i32|f64)\(\)" "$www/transport.js" || { echo "AgOpenWeb's settings have no $name any more: look at build/agopenweb-aow-language.js" >&2; exit 1; }
done
for name in proportionalGain minPwm maxPwm steerResponseHold integralGain; do
	grep -q "case \"autosteer\.$name\":" "$tmp"/app/Shared/AgOpenWeb.RemoteWiring/RemoteServerWiring*.cs || { echo "AgOpenWeb sets $name in another way: look at build/agopenweb-aow-language.js" >&2; exit 1; }
done
# ... and the implement's offset, when the driver measured the joints of the passes with a tape.
grep -q '^          const tool = {' "$www/transport.js" && grep -q '\boffset: f64(), overlap: f64(),' "$www/transport.js" && grep -q '\bisReversible: !!u8()' "$www/transport.js" &&
	grep -q 'case "tool.offset":' "$tmp"/app/Shared/AgOpenWeb.RemoteWiring/RemoteServerWiring*.cs && grep -q 'case "profile.save":' "$tmp"/app/Shared/AgOpenWeb.RemoteWiring/RemoteServerWiring.cs ||
	{ echo "AgOpenWeb keeps the implement's offset in another way: look at build/agopenweb-aow-language.js" >&2; exit 1; }
grep -q 'case "autosteer.sendSave":' "$tmp"/app/Shared/AgOpenWeb.RemoteWiring/RemoteServerWiring.cs || { echo "AgOpenWeb sends its steer settings in another way: look at build/agopenweb-aow-language.js" >&2; exit 1; }
cp "$here/agopenweb-aow-language.js" "$www/js/aow-language.js"
# What the driver tells the helper to do is done in the program's page, by the commands of the program's own buttons, and is done when
# the program tells it back.
deeds=''
if [ -n "$ask" ] && [ -f "$ask/ui/deeds.js" ]; then
	for name in autosteer.toggle section.master section.manual youturn.toggle youturn.manualLeft youturn.manualRight track.nudgeLeft track.nudgeRight track.fineNudgeLeft \
			track.fineNudgeRight track.snapPivot track.cycle track.cycleBack contour.toggle headland.toggle flag.placeHere display.toggleTheme \
			sim.speedUp sim.stop youturn.skipCycle youturn.skipToggle track.autoTrack track.resetNudge tram.cycle; do
		grep -q "\"$name\" => vm\." "$tmp"/app/Shared/AgOpenWeb.RemoteWiring/RemoteServerWiring.cs || { echo "AgOpenWeb has no command $name any more: look at ui/deeds.js of AgOpenAI" >&2; exit 1; }
	done
	for name in sim.toggleEnable section.toggle section.toggleZone; do
		grep -q "case \"$name\":" "$tmp"/app/Shared/AgOpenWeb.RemoteWiring/RemoteServerWiring.cs || { echo "AgOpenWeb has no command $name any more: look at ui/deeds.js of AgOpenAI" >&2; exit 1; }
	done
	for name in sectionAuto sectionManual youturn contour headlandOn isDayMode autoTrack isSectionsNotZones; do
		grep -q "\b$name: !!u8()" "$www/transport.js" || { echo "AgOpenWeb's state has no $name any more: look at ui/deeds.js of AgOpenAI" >&2; exit 1; }
	done
	grep -q 'op\.nudgeOffset = f32()' "$www/transport.js" && grep -q '\bnudgeDistance: i32()' "$www/transport.js" && grep -q '\bactiveTrackName: ' "$www/transport.js" &&
		grep -q 'flags\[k\] = {' "$www/transport.js" && grep -q '^function showHostToast(msg, stays)' "$www/js/alerts.js" && grep -q "^let toastMsg = ''" "$www/js/alerts.js" ||
		{ echo "AgOpenWeb's page tells how things are in another way: look at build/agopenweb-aow-language.js" >&2; exit 1; }
	grep -q '\bskipRows: u8(), skipMode: u8(), tramMode: u8()' "$www/transport.js" && grep -q '\bzones: i32(), zoneRanges: rdI32()' "$www/transport.js" && grep -q '\bsimEnabled = !!u8(), simSpeedKph = f32()' "$www/transport.js" && grep -q '\bsim10x = !!u8()' "$www/transport.js" &&
		grep -q '\bactualSteerAngle = f32(), sensorPercent = f32()' "$www/transport.js" && grep -q '^let pxPerM = ' "$www/js/core.js" && grep -q '^let pitch = ' "$www/js/core.js" && grep -q '^const MAX_PITCH = ' "$www/js/core.js" ||
		{ echo "AgOpenWeb keeps its simulator, its sections or its map in another way: look at build/agopenweb-aow-language.js" >&2; exit 1; }
	cp "$ask/ui/deeds.js" "$www/js/aow-deeds.js"
	deeds='\n\1<script src="/js/aow-deeds.js"></script>'
fi
# Machines that work together (docs/TOGETHER.md) draw on the map...
grep -q '^function drawCoverageEdgeSk(canvas)' "$www/js/map-layers.js" && grep -q '^  drawCoverageEdgeSk(canvas);' "$www/js/frame.js" &&
	grep -q '^  toolFootprintSk(canvas);' "$www/js/frame.js" && grep -q '^function w2s(e, n)' "$www/js/projection.js" &&
	grep -q '^  if (rp) { vehicleSk(canvas, rp);' "$www/js/frame.js" && grep -q '^function drawHitchSk(canvas)' "$www/js/map-draw.js" &&
	grep -q '^function vehicleSk(canvas, p)' "$www/js/map-draw.js" && grep -q '^function renderTool()' "$www/js/overlays.js" &&
	grep -q '^function renderPose()' "$www/js/overlays.js" && grep -q '^let scene ' "$www/js/core.js" && grep -q '^let tick ' "$www/js/core.js" && grep -q '^let config ' "$www/js/core.js" ||
	{ echo "AgOpenWeb draws its map in another way: look at build/agopenweb-aow-together.js" >&2; exit 1; }
cp "$here/agopenweb-aow-together.js" "$www/js/aow-together.js"
# The program draws the machines in 3D itself. It tells which make and which tool it draws, for the others to see.
sed -i 's|^  return { choose\b|  return { looks: () => looks, choose|' "$www/js/machines.js"
grep -q 'looks: () => looks' "$www/js/machines.js" && grep -q '= config\.look || looks;' "$www/js/machines.js" ||
	{ echo "AgOpenWeb draws its machines in another way: look at build/agopenweb-aow-together.js" >&2; exit 1; }
grep -q '\.stk-open' "$www/js/stick.js" || { echo "AgOpenWeb has no .stk-open any more: look at build/agopenweb-aow-language.js" >&2; exit 1; }
# ...and share their worked area. Two lines of the program change, in this copy only.
wiring=$tmp/app/Shared/AgOpenWeb.RemoteWiring
mkdir "$wiring/Together" && cp "$here"/../together/*.cs "$wiring/Together/"
sed -i 's|<ICoverageMapService, CoverageMapService>()|<ICoverageMapService, AgOpenOS.Together.SharedCoverage>()|' "$wiring/BackendServices.cs"
sed -i 's|^\( *\)return new WebBackend { Server = server, ViewModel = vm };|\1AgOpenOS.Together.Together.Start(sp);\n&|' "$wiring/WebBackend.cs"
grep -q 'Together.SharedCoverage>()' "$wiring/BackendServices.cs" && grep -q 'Together.Together.Start(sp);' "$wiring/WebBackend.cs" &&
	grep -q 'readonly object _coverageLock' "$tmp/app/Shared/AgOpenWeb.Services/Coverage/CoverageMapService.cs" ||
	{ echo "AgOpenWeb is put together in another way: look at together/ and docs/TOGETHER.md" >&2; exit 1; }
# The implement's own screen reaches the bus through a CAN card of this machine: offered with the gateways on the network. The
# program shows the button only where there is something to connect it to.
screen=$tmp/app/Shared/AgOpenWeb.VirtualTerminal/VirtualTerminalService.cs
sed -i 's|_settings.Settings.VtGatewayName, _gateways, |_settings.Settings.VtGatewayName, OwnCards.And(_gateways), |' "$screen"
grep -q 'OwnCards.And(_gateways)' "$screen" && grep -q 'internal sealed record FoundGateway(' "$screen" && grep -qE "\b(m|link)\.state !== 'off' \|\| \((m|link)\.gateways \|\| \[\]\)\.length > 0" "$www/js/vt.js" &&
	grep -q 'Default = SwitchedFeature.VirtualTerminal;' "$tmp/app/Shared/AgOpenWeb.Models/FeatureSwitches.cs" ||
	{ echo "AgOpenWeb shows the implement's own screen in another way: look at build/agopenweb-aow-screen.cs" >&2; exit 1; }
cp "$here/agopenweb-aow-screen.cs" "$tmp/app/Shared/AgOpenWeb.VirtualTerminal/OwnCards.cs"
sed -i 's|^\( *\)<script src="/js/frame.js"></script>|&'"$deeds"'\n\1<script src="/js/aow-language.js"></script>\n\1<script src="/js/aow-together.js"></script>|' "$www/index.html"
grep -q 'js/aow-together.js' "$www/index.html" && { [ -z "$deeds" ] || grep -q 'js/aow-deeds.js' "$www/index.html"; } || { echo "no place for the language script in index.html" >&2; exit 1; }

# The version the program shows stays that of its commit, without "-dirty".
printf '%s\n' '/Shared/AgOpenWeb.RemoteServer/wwwroot/js/aow-*.js' /Shared/AgOpenWeb.RemoteWiring/Together/ /Shared/AgOpenWeb.VirtualTerminal/OwnCards.cs >>"$tmp/app/.git/info/exclude"
git -C "$tmp/app" update-index --assume-unchanged Shared/AgOpenWeb.RemoteServer/wwwroot/{index.html,js/machines.js} \
	Shared/AgOpenWeb.RemoteWiring/BackendServices.cs Shared/AgOpenWeb.RemoteWiring/WebBackend.cs Shared/AgOpenWeb.VirtualTerminal/VirtualTerminalService.cs
test -z "$(git -C "$tmp/app" status --porcelain)"

# ReadyToRun: compiled ahead, so a slow processor has less to do at every start.
dotnet publish "$tmp/app/Platforms/AgOpenWeb.Desktop/AgOpenWeb.Desktop.csproj" -c Release -r linux-x64 \
	--self-contained true -p:DesktopOnly=true -p:PublishTrimmed=false -p:PublishSingleFile=false \
	-p:PublishReadyToRun=true -o "$out"
# The names of its buttons in every language, for the answers of the "?": they come and go with the program they are in.
cp -r "$www/i18n" "$out/i18n"
test -s "$out/i18n/en.json"
