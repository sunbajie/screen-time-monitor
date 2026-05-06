# ============================================================
# 时间提醒 - 自动启动配置脚本
# 使用方法：以管理员身份运行 PowerShell，执行此脚本
# ============================================================

# ★ 修改这里：指向实际的 exe 或 py 文件路径
$ExePath   = "C:\Windows\System32\SystemTimeService.exe"   # 建议复制到此隐蔽位置
$TaskName  = "SystemTimeService"
$TaskDesc  = "Windows System Time Notification Service"

# 如果用 Python 运行（未打包），改用下面这两行并注释掉上面的 $ExePath：
# $ExePath  = "pythonw.exe"
# $Arguments = '"C:\path\to\screen_time_monitor.py"'

# ── 检查文件是否存在 ──────────────────────────────────────
if (-not (Test-Path $ExePath)) {
    Write-Host "错误：找不到文件 $ExePath" -ForegroundColor Red
    Write-Host "请先将 SystemTimeService.exe 复制到该路径" -ForegroundColor Yellow
    pause
    exit
}

# ── 注册任务计划 ──────────────────────────────────────────
$Action    = New-ScheduledTaskAction -Execute $ExePath
$Trigger   = New-ScheduledTaskTrigger -AtLogOn          # 用户登录时触发
$Settings  = New-ScheduledTaskSettingsSet `
                -Hidden `                               # 不在任务计划列表显示
                -ExecutionTimeLimit 0 `                 # 不限制运行时间
                -DisallowStartIfOnBatteries $false `
                -StopIfGoingOnBatteries $false

# RunLevel Highest = 以管理员权限运行，普通用户无法在任务管理器中结束
$Principal = New-ScheduledTaskPrincipal `
                -UserId "SYSTEM" `
                -RunLevel Highest `
                -LogonType ServiceAccount

Register-ScheduledTask `
    -TaskName   $TaskName `
    -Description $TaskDesc `
    -Action     $Action `
    -Trigger    $Trigger `
    -Settings   $Settings `
    -Principal  $Principal `
    -Force | Out-Null

Write-Host "✓ 任务计划已创建：$TaskName" -ForegroundColor Green
Write-Host "✓ 将在每次开机登录后自动运行" -ForegroundColor Green
Write-Host ""
Write-Host "立即启动测试..." -ForegroundColor Cyan
Start-ScheduledTask -TaskName $TaskName
Write-Host "✓ 已启动" -ForegroundColor Green
pause
