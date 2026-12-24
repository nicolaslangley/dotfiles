#!/bin/zsh
# Builds and registers "Sublime URL Handler.app" in ~/Applications, which opens these links in Sublime Text:
#   subl://open?url=file:///abs/path&line=N[&column=M]      a file position
#   subl://symbol?name=Class::Member[&path=/abs/hint][&line=N]  a C/C++ symbol, resolved by clangd
# Symbol links are resolved by the clangd_goto_symbol plugin in sublime/text/User (symlinked into Sublime).
set -euo pipefail

APP="$HOME/Applications/Sublime URL Handler.app"
SUBL="/Applications/Sublime Text.app/Contents/SharedSupport/bin/subl"
LSREGISTER="/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"

[[ -x "$SUBL" ]] || { echo "Sublime Text CLI not found at $SUBL" >&2; exit 1; }

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

cat > "$tmp/handler.applescript" <<'EOF'
on open location theURL
	set opener to POSIX path of (path to resource "open-subl-url.sh")
	do shell script quoted form of opener & " " & quoted form of theURL
end open location
EOF

mkdir -p "$HOME/Applications"
rm -rf "$APP"
osacompile -o "$APP" "$tmp/handler.applescript"

cat > "$APP/Contents/Resources/open-subl-url.sh" <<EOF
#!/bin/zsh
url="\$1"
if [[ "\$url" == subl://symbol* ]]; then
	safe="\${url//\\\\/%5C}"
	safe="\${safe//\"/%22}"
	exec "$SUBL" --command "clangd_goto_symbol {\"url\": \"\$safe\"}"
fi
query="\${url#*\\?}"
file="" line="" column=""
for pair in \${(s:&:)query}; do
	key="\${pair%%=*}"
	value="\${pair#*=}"
	value=\$(printf '%b' "\${value//\\%/\\\\x}")
	case "\$key" in
		url) file="\${value#file://}" ;;
		line) line="\$value" ;;
		column) column="\$value" ;;
	esac
done
[[ -n "\$file" ]] || exit 1
target="\$file"
[[ -n "\$line" ]] && target="\$target:\$line"
[[ -n "\$line" && -n "\$column" ]] && target="\$target:\$column"
exec "$SUBL" "\$target"
EOF
chmod +x "$APP/Contents/Resources/open-subl-url.sh"

plist="$APP/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier local.sublime-url-handler" "$plist" 2>/dev/null \
	|| /usr/libexec/PlistBuddy -c "Add :CFBundleIdentifier string local.sublime-url-handler" "$plist"
/usr/libexec/PlistBuddy -c "Add :LSUIElement bool true" "$plist"
/usr/libexec/PlistBuddy -c "Add :CFBundleURLTypes array" "$plist"
/usr/libexec/PlistBuddy -c "Add :CFBundleURLTypes:0 dict" "$plist"
/usr/libexec/PlistBuddy -c "Add :CFBundleURLTypes:0:CFBundleURLName string Sublime Text URL" "$plist"
/usr/libexec/PlistBuddy -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes array" "$plist"
/usr/libexec/PlistBuddy -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes:0 string subl" "$plist"

codesign --force --deep --sign - "$APP"
"$LSREGISTER" -f "$APP"
echo "Installed $APP"
