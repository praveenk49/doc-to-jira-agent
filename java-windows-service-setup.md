# Run a Java backend as a Windows service with WinSW

A step-by-step guide to running any Java JAR as a Windows service on Windows Server, deploying new versions, and rolling back.

## Choose your values first

The guide uses the placeholder values below. Pick the real ones for your service and replace them everywhere in the commands and the XML.

| Placeholder | Meaning | Example |
| --- | --- | --- |
| `C:\services\myapp` | Folder the service lives in | `C:\services\orders-api` |
| `app.jar` | Fixed file name of the backend JAR on the server | `orders-api.jar` |
| `myapp` | Service id (no spaces), used in all commands | `orders-api` |
| `My App Service` | Display name shown in Services | `Orders API Service` |
| `myapp-service` | Base name of the WinSW exe and XML | `orders-api-service` |
| `8080` | Port the backend listens on | `8081` |
| `C:\Program Files\Java\jdk-21` | JDK install folder | `C:\Program Files\Java\jdk-17` |

Each service gets its own folder and its own copy of the WinSW exe. To run several Java services on one server, repeat the first-time setup with different values.

## How it works

Windows cannot run `java -jar` as a service by itself, so **WinSW** (Windows Service Wrapper) sits in between:

1. Windows starts the service, which is `myapp-service.exe` (WinSW, renamed).
2. WinSW reads `myapp-service.xml` (same base name as the exe) for what to run.
3. WinSW starts `java.exe -jar app.jar` in `C:\services\myapp` and keeps it running.
4. WinSW writes the app's console output to `myapp-service.out.log` and errors to `myapp-service.err.log`.
5. Stopping the service makes WinSW stop the Java process.

Final folder layout:

| File | Purpose |
| --- | --- |
| `C:\services\myapp\app.jar` | The live backend JAR |
| `C:\services\myapp\app_old.jar` | Previous JAR, kept for rollback |
| `C:\services\myapp\myapp-service.exe` | The service wrapper (WinSW) |
| `C:\services\myapp\myapp-service.xml` | The service definition |
| `C:\services\myapp\myapp-service.out.log` | Application log (stdout), created on first start |
| `C:\services\myapp\myapp-service.err.log` | Application errors (stderr), created on first start |
| `C:\services\myapp\myapp-service.wrapper.log` | WinSW's own start/stop log, created on first start |

## Prerequisites

- A Windows Server login with **Administrator** rights (installing and controlling services needs it).
- The **JDK** version the JAR was built for (for example JDK 21).
- **.NET Framework 4.x**, which the WinSW `.NET4` build needs. Windows Server 2016 and later already include it.
- The backend JAR from the build, plus any port, database and firewall details the app needs.

## First-time setup

Run every command in **PowerShell opened as Administrator** (right-click PowerShell, then *Run as administrator*).

### Step 1: Install the JDK

1. Install the JDK (Oracle JDK or an OpenJDK build such as Eclipse Temurin) to its default folder, for example `C:\Program Files\Java\jdk-21`.
2. Check it runs:

```powershell
& "C:\Program Files\Java\jdk-21\bin\java.exe" -version
```

It should print the expected version. Use this exact `java.exe` path in the XML in Step 4.

### Step 2: Create the folder and copy the JAR

```powershell
New-Item -ItemType Directory -Force C:\services\myapp
```

Copy the backend JAR into `C:\services\myapp` and name it exactly `app.jar`. The XML refers to this name, so every future release must be copied in under the same name.

### Step 3: Get WinSW

1. Open the WinSW releases page: <https://github.com/winsw/winsw/releases>.
2. From release **v2.12.0**, download `WinSW.NET4.exe`.
3. Save it in `C:\services\myapp` and rename it to `myapp-service.exe`.
4. Right-click the file, choose *Properties*, and tick *Unblock* if that box is shown, then click OK.

The exe and the XML must share a base name (`myapp-service.exe` reads `myapp-service.xml`). If you rename one, rename the other to match.

### Step 4: Create the service definition (XML)

Create `C:\services\myapp\myapp-service.xml` in Notepad with this content, using your values:

```xml
<?xml version="1.0"?>
<service>
  <id>myapp</id>
  <name>My App Service</name>
  <description>Java backend for My App</description>
  <executable>C:\Program Files\Java\jdk-21\bin\java.exe</executable>
  <arguments>-jar app.jar</arguments>
  <workingdirectory>C:\services\myapp</workingdirectory>
</service>
```

| Tag | Meaning |
| --- | --- |
| `id` | Internal service name used by commands (`Start-Service myapp`). Must be unique on the server. |
| `name` | Display name shown in Services (`services.msc`). |
| `description` | Text shown in the Description column. |
| `executable` | Full path to `java.exe`. |
| `arguments` | Arguments passed to Java. `-jar app.jar` runs the JAR. JVM options (for example `-Xmx2g`) go before `-jar`; app options (for example `--spring.profiles.active=prod`) go after `app.jar`. |
| `workingdirectory` | Folder the app runs in. Lets the relative name `app.jar` resolve, and is where the app reads and writes relative files. |

When saving in Notepad, set *Save as type* to *All Files* so the file does not become `myapp-service.xml.txt`.

### Step 5: Test the JAR by hand first

This proves Java and the JAR work before the service is involved.

```powershell
Set-Location C:\services\myapp
& "C:\Program Files\Java\jdk-21\bin\java.exe" -jar app.jar
```

Wait until the log shows the app has started, check it responds (for example open its URL or health endpoint in a browser), then press **Ctrl+C** to stop it.

### Step 6: Install the service

```powershell
Set-Location C:\services\myapp
.\myapp-service.exe install
```

Check it is registered:

```powershell
Get-Service myapp
```

It should show **My App Service** with status **Stopped**. It also appears in `services.msc`.

### Step 7: Set the startup type

WinSW installs the service as **Automatic**: it starts on every reboot. That is usually what a backend needs.

To require a manual start after reboots instead:

```powershell
Set-Service myapp -StartupType Manual
```

To set it back to start on reboot:

```powershell
Set-Service myapp -StartupType Automatic
```

The service runs as **Local System** by default.

### Step 8: Start the service and confirm it runs

```powershell
Start-Service myapp
Get-Service myapp
```

Status should be **Running**. Then watch the application log until startup finishes (Ctrl+C stops watching, not the service):

```powershell
Get-Content C:\services\myapp\myapp-service.out.log -Tail 50 -Wait
```

Check the app answers on its port:

```powershell
Test-NetConnection localhost -Port 8080
```

### Step 9: Open the firewall port (only if other machines call the backend)

```powershell
New-NetFirewallRule -DisplayName "My App Service 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow
```

## Deploying a new JAR

Always stop the service before replacing the JAR. While Java runs, Windows locks `app.jar`, so a copy over it fails with "file in use", or a half-written file crashes the app on next start.

The XML is not touched during a deploy. Only the JAR changes.

### Step 1: Copy the new JAR onto the server

Put the new build somewhere temporary first, for example `C:\deploy\app.jar`. Do not copy it into `C:\services\myapp` yet.

### Step 2: Stop the service

```powershell
Stop-Service myapp
Get-Service myapp
```

Wait until the status shows **Stopped**. In the GUI: `services.msc`, right-click **My App Service**, then *Stop*.

### Step 3: Keep the current JAR as the rollback copy

```powershell
Set-Location C:\services\myapp
Remove-Item .\app_old.jar -ErrorAction SilentlyContinue
Rename-Item .\app.jar app_old.jar
```

This replaces the previous rollback copy. To keep a history instead, add the date to the name:

```powershell
Rename-Item .\app.jar ("app_" + (Get-Date -Format yyyyMMdd_HHmm) + ".jar")
```

### Step 4: Put the new JAR in place

```powershell
Copy-Item C:\deploy\app.jar C:\services\myapp\app.jar
```

The name must be exactly `app.jar`, whatever the build called it (for example `app-1.4.2.jar` must be renamed).

### Step 5: Start the service

```powershell
Start-Service myapp
Get-Service myapp
```

In the GUI: right-click the service, then *Start*.

### Step 6: Verify the new version

1. Watch the log until startup completes and check for errors:

   ```powershell
   Get-Content C:\services\myapp\myapp-service.out.log -Tail 100 -Wait
   ```

2. Check the error log for anything new:

   ```powershell
   Get-Content C:\services\myapp\myapp-service.err.log -Tail 50
   ```

3. Call the backend (its URL or health endpoint) and test the change that was deployed.

If anything is wrong, roll back (next section).

### The whole deploy in one script

Save as `C:\services\myapp\deploy.ps1`, set the three values at the top, and run it from an Administrator PowerShell with `C:\services\myapp\deploy.ps1 C:\deploy\app.jar`. It stops on the first error.

```powershell
param([Parameter(Mandatory)][string]$NewJar)
$ErrorActionPreference = 'Stop'
$svc     = 'myapp'                 # service id
$dir     = 'C:\services\myapp'     # service folder
$jar     = 'app.jar'               # JAR name the XML runs
$logBase = 'myapp-service'         # WinSW exe/XML base name

if (-not (Test-Path $NewJar)) { throw "New JAR not found: $NewJar" }
$oldJar = [IO.Path]::GetFileNameWithoutExtension($jar) + '_old.jar'

Stop-Service $svc
(Get-Service $svc).WaitForStatus('Stopped', '00:01:00')

Remove-Item "$dir\$oldJar" -ErrorAction SilentlyContinue
Rename-Item "$dir\$jar" $oldJar
Copy-Item $NewJar "$dir\$jar"

Start-Service $svc
Get-Service $svc
Get-Content "$dir\$logBase.out.log" -Tail 30
```

## Rolling back to the previous JAR

If the new version fails, put `app_old.jar` back the same way: stop, swap, start.

```powershell
Stop-Service myapp
Set-Location C:\services\myapp
Rename-Item .\app.jar app_failed.jar
Rename-Item .\app_old.jar app.jar
Start-Service myapp
Get-Content .\myapp-service.out.log -Tail 50 -Wait
```

Keep `app_failed.jar` until the problem is understood, then delete it. Before the next deploy, make sure `app.jar` is the version you want to keep as the rollback copy.

## Day-to-day commands

Run from an Administrator PowerShell. The WinSW column runs from `C:\services\myapp` and does the same thing.

| Task | PowerShell | WinSW |
| --- | --- | --- |
| Status | `Get-Service myapp` | `.\myapp-service.exe status` |
| Start | `Start-Service myapp` | `.\myapp-service.exe start` |
| Stop | `Stop-Service myapp` | `.\myapp-service.exe stop` |
| Restart | `Restart-Service myapp` | `.\myapp-service.exe restart` |
| Follow app log | `Get-Content C:\services\myapp\myapp-service.out.log -Tail 50 -Wait` | |
| See errors | `Get-Content C:\services\myapp\myapp-service.err.log -Tail 50` | |
| Find the Java processes | `Get-CimInstance Win32_Process -Filter "Name='java.exe'" \| Select ProcessId, CommandLine` | |
| Remove the service | `Stop-Service myapp`, then `.\myapp-service.exe uninstall` | |

The GUI does the same: press Win+R, type `services.msc`, find **My App Service**, and right-click for Start, Stop or Restart.

Changing the XML (for example new Java arguments) needs a restart to take effect: stop the service, edit and save the XML, start the service.

## Troubleshooting

Check the three logs in the service folder first: `myapp-service.wrapper.log` (did WinSW start Java?), `myapp-service.err.log` (Java errors), `myapp-service.out.log` (the app's own log).

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `install` or `start` says access denied | PowerShell not run as Administrator | Reopen PowerShell with *Run as administrator* |
| `install` says the service already exists | A service with that id is already installed | Pick another id, or stop and `uninstall` the existing one first |
| Service starts then stops at once | Java exits on startup: wrong JDK path, missing JAR, port in use, bad config | Read `err.log` and `out.log`; run the JAR by hand (First-time setup, Step 5) to see the error |
| `Error 1053` / service did not respond | WinSW cannot read its XML, or .NET Framework 4 is missing | Check the XML name matches the exe and is valid XML; install .NET Framework 4.8 |
| `Unable to access jarfile app.jar` in `err.log` | JAR missing or named differently | Make sure the JAR exists in the service folder with exactly the name in `<arguments>` |
| Copying the new JAR fails: file in use | Service still running | Stop the service and wait for **Stopped** before copying |
| `Address already in use` / port bind error | Old Java process still running, or another app on the port | `netstat -ano \| findstr :8080` to find the PID, then check what it is before stopping it |
| `deploy.ps1 cannot be loaded because running scripts is disabled` | PowerShell execution policy | Run once in that window: `Set-ExecutionPolicy -Scope Process Bypass` |
| `out.log` grows to hundreds of MB | WinSW appends forever by default | Add log rotation (Optional improvements) |

## Optional improvements

The minimal setup above works as is. These additions are optional; each goes inside `<service>` in the XML.

| Add | What it does |
| --- | --- |
| `<onfailure action="restart" delay="10 sec"/>` | Restarts the backend automatically if Java crashes |
| `<log mode="roll-by-size"><sizeThreshold>10240</sizeThreshold><keepFiles>8</keepFiles></log>` | Rotates logs at 10 MB, keeps 8 files |
| `-Xms512m -Xmx2g` at the start of `<arguments>` | Fixes the Java heap size (pick values for the server's RAM) |
| `<startmode>Manual</startmode>` | Installs the service as Manual instead of Automatic |

To apply `<log>` or `<arguments>` changes: stop the service, edit the XML, start it. `<onfailure>` and `<startmode>` are only read at install time, so run `.\myapp-service.exe uninstall` then `.\myapp-service.exe install` after editing (with the service stopped), or set them in `services.msc` on the *General* and *Recovery* tabs.
