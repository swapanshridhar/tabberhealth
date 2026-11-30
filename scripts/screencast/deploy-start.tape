Output deploy-start.mp4
Set Shell "bash"
Set FontSize 24
Set Width 1440
Set Height 900
Set Padding 40
Set Theme "Catppuccin Latte"
Set TypingSpeed 40ms
Hide
Type "cd WORKDIR && export PS1='$ ' && clear"
Enter
Show
Sleep 800ms
Type "# TabberHealth is one container. In an empty folder with compose.yaml:"
Enter
Sleep 600ms
Type "docker compose up -d"
Enter
Sleep 4s
Type "# TabberHealth prints a one-time setup code, so only you can set it up:"
Enter
Sleep 12s
Type "docker logs tabberhealth 2>&1 | grep 'Setup code'"
Enter
Sleep 5s
