# The IIS/.NET Framework image and the GKE Windows node share the LTSC 2022 family.
FROM mcr.microsoft.com/dotnet/framework/aspnet:4.8-windowsservercore-ltsc2022@sha256:ec04e733695f49a0dc9132184f6b06704866b34f422004093c1972512c86259e AS production
COPY dist/ C:/inetpub/wwwroot/
COPY services/iis/App_Code/ C:/inetpub/wwwroot/App_Code/
COPY pkg/outsystems/sql/ C:/inetpub/wwwroot/Queries/
COPY services/iis/web.config C:/inetpub/wwwroot/web.config
COPY ["services/iis/powershell/", "C:/Program Files/WindowsPowerShell/Modules/"]
COPY services/iis/Initialize.ps1 C:/outsystems/Initialize.ps1
COPY services/iis/runtime.json C:/inetpub/wwwroot/runtime.json
COPY services/iis/Start.ps1 C:/outsystems/Start.ps1
ENTRYPOINT ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-File", "C:\\outsystems\\Start.ps1"]
