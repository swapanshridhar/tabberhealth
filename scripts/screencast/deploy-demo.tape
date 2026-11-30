Output deploy-demo.mp4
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
Sleep 600ms
Type "# Optional: add a made-up family with years of reports, to look around:"
Enter
Sleep 500ms
Type "docker compose exec tabberhealth tabberhealth demo --account-email sam@example.com"
Enter
Sleep 9s
