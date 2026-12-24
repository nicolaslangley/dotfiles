#!/usr/bin/env bash

# macOS-specific setup
echo ""
echo "--------------------------------------------"
echo "Setting up macOS-specific configuration..."
echo "--------------------------------------------"

# Check if brew is already installed
if [[ $(command -v brew) == "" ]]; then
  # Install brew if not found
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
fi

eval "$(/opt/homebrew/bin/brew shellenv)"

# Setup Brew using Brewfile
echo ""
echo "Setting up Homebrew..."
BREWFILE_PATH="$DOTFILES_DIR/brew/Brewfile"
if [ -f "$BREWFILE_PATH" ]; then
    echo "  Installing dependencies from $BREWFILE_PATH..."
    brew bundle check --file="$BREWFILE_PATH" || brew bundle install --file="$BREWFILE_PATH"
else
    echo "  Error: Brewfile not found at $BREWFILE_PATH"
fi

echo ""
echo "Setting up Sublime Merge..."
SUBLIME_MERGE_PACKAGE_DIR=~/Library/Application\ Support/Sublime\ Merge/Packages
SUBLIME_MERGE_USER_DIR=$SUBLIME_MERGE_PACKAGE_DIR/User

echo "  Symlinking settings..."
rm -rf "$SUBLIME_MERGE_USER_DIR"
mkdir -p "$SUBLIME_MERGE_USER_DIR"
# Symlink all files from sublime/merge/User/ except the platform specific ones
for file in "$DOTFILES_DIR/sublime/merge/User/"*; do
  filename=$(basename "$file")
  if [[ "$filename" != "Preferences-macOS.sublime-settings" && "$filename" != "Preferences-Windows.sublime-settings" ]]; then
    ln -sf "$file" "$SUBLIME_MERGE_USER_DIR/$filename"
  fi
done
# Symlink macOS specific preferences as Preferences.sublime-settings
ln -sf "$DOTFILES_DIR/sublime/merge/User/Preferences-macOS.sublime-settings" "$SUBLIME_MERGE_USER_DIR/Preferences.sublime-settings"

echo "  Copying Ayu Mirage Theme..."
rm -rf "$SUBLIME_MERGE_PACKAGE_DIR/ayu-mirage-theme"
cp -r "$DOTFILES_DIR/sublime/merge/ayu-mirage-theme" "$SUBLIME_MERGE_PACKAGE_DIR/ayu-mirage-theme"

# Create symlink for smerge CLI command
if [[ -L /usr/local/bin/smerge ]]; then
  echo "  Sublime Merge CLI symlink already exists. Skipping..."
else
  echo "  Setting up Sublime Merge CLI..."
  sudo ln -sf /Applications/Sublime\ Merge.app/Contents/SharedSupport/bin/smerge /usr/local/bin/smerge
fi

# Setup Sublime Text configuration
echo ""
echo "Setting up Sublime Text..."
SUBLIME_TEXT_PACKAGE_DIR=~/Library/Application\ Support/Sublime\ Text/Packages
SUBLIME_TEXT_USER_DIR="$SUBLIME_TEXT_PACKAGE_DIR/User"

echo "  Symlinking settings..."
rm -rf "$SUBLIME_TEXT_USER_DIR"
ln -sfh $DOTFILES_DIR/sublime/text/User ~/Library/Application\ Support/Sublime\ Text/Packages/User
echo "  Copying BetterFindBuffer package..."
rm -rf "$SUBLIME_TEXT_PACKAGE_DIR/BetterFindBuffer"
cp -r "$DOTFILES_DIR/sublime/text/BetterFindBuffer" "$SUBLIME_TEXT_PACKAGE_DIR/BetterFindBuffer"
echo "  Copying OpenInXcode package..."
rm -rf "$SUBLIME_TEXT_PACKAGE_DIR/OpenInXcode"
cp -r "$DOTFILES_DIR/sublime/text/OpenInXcode" "$SUBLIME_TEXT_PACKAGE_DIR/OpenInXcode"
echo "  Copying LLDBBreakpoints package..."
rm -rf "$SUBLIME_TEXT_PACKAGE_DIR/LLDBBreakpoints"
cp -r "$DOTFILES_DIR/sublime/text/LLDBBreakpoints" "$SUBLIME_TEXT_PACKAGE_DIR/LLDBBreakpoints"
echo "  Symlinking Claude Code IDE package..."
CLAUDE_IDE_DIR=~/Developer/tools/sublime-claude-code
if [ ! -d "$CLAUDE_IDE_DIR" ]; then
  git clone -b diff-review-inline git@github.com:nicolaslangley/sublime-claude-code.git "$CLAUDE_IDE_DIR"
fi
ln -sfh "$CLAUDE_IDE_DIR" "$SUBLIME_TEXT_PACKAGE_DIR/Claude Code IDE"
echo "  Installing subl:// URL handler..."
zsh "$DOTFILES_DIR/sublime/text/install-subl-url-handler.sh"

# LLDB. We don't manage ~/.lldbinit — it's generated externally, with the type
# formatter imports written there directly. We only provide opt-in breakpoint
# persistence, sourced on demand (see lldb/lldb-breakpoints).
echo ""
echo "Setting up LLDB..."
echo "  Symlinking lldb-breakpoints..."
ln -sf "$DOTFILES_DIR/lldb/lldb-breakpoints" ~/.lldb-breakpoints

# Copy Ayu mirage theme to Xcode
echo ""
echo "Setting up Xcode..."
echo "  Copying Ayu Mirage Theme..."
mkdir -p ~/Library/Developer/Xcode/UserData/FontAndColorThemes
cp -f $DOTFILES_DIR/themes/xcode/Ayu\ Mirage.xccolortheme ~/Library/Developer/Xcode/UserData/FontAndColorThemes/

# Alacritty (macOS-specific config)
echo ""
echo "Setting up Alacritty..."
mkdir -p ~/.config/alacritty
echo "  Symlinking configuration..."
ln -sf $DOTFILES_DIR/alacritty/alacritty-macos.toml ~/.config/alacritty/alacritty.toml

# Ghostty
echo ""
echo "Setting up Ghostty..."
mkdir -p ~/.config/ghostty
echo "  Symlinking configuration..."
ln -sf $DOTFILES_DIR/ghostty/config ~/.config/ghostty/config

# Rex
echo ""
echo "Setting up Rex..."
mkdir -p ~/.config/rex
echo "  Symlinking configuration..."
ln -sf $DOTFILES_DIR/rex/init.lua ~/.config/rex/init.lua
echo ""
echo "----"
echo "Note: Rex themes can't be set from init.lua. To use Ayu Mirage, run"
echo "  'Import Theme File' from the Rex command palette and pick:"
echo "  $DOTFILES_DIR/rex/themes/Ayu Mirage"
echo "----"
