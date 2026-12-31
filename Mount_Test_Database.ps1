param([int]$AppId = 27)
& "$PSScriptRoot\Disposable_Streamlit.cmd" --mount --app-id $AppId
exit $LASTEXITCODE
