# Windows-Specific Setup

## Alacritty
Install Alacritty terminal emulator from:
https://alacritty.org/

## Python
Install Python from the official Python website:
https://www.python.org/downloads/

## Git Bash and Zsh
On Windows, install Git Bash first:
https://gitforwindows.org/

Then install Zsh in Git Bash by following these steps:
https://dominikrys.com/posts/zsh-in-git-bash-on-windows/#installing-zsh-in-git-bash

Create a `.bashrc` with the following contents:

```sh
/c/Windows/System32/chcp.com 65001 > /dev/null 2>&1

if [ -t 1 ]; then
  exec zsh
fi
```

Install fzf to `~/.fzf` by following these steps:
https://github.com/junegunn/fzf?tab=readme-ov-file#using-git

Install The RAD Debugger from:
https://github.com/EpicGamesExt/raddebugger/releases
