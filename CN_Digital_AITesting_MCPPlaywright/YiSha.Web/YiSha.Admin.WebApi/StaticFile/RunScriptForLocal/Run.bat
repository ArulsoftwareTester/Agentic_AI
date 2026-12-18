@echo off
REM Bat：Creating a virtual environment、install pyotp package and run OTPDe.py

REM Check Python is installed or not
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo Python is not installed or not setting the path to System environment variables
    pause
    exit /b
)

REM 1. Creating a virtual environment
echo Creating Python virtual environment...
python -m venv venv
if %errorlevel% neq 0 (
    echo Create environment fail
    pause
    exit /b
)

REM 2. Activate  Python virtual environment then install pyotp package
echo Activate  Python virtual environment then install pyotp package...
call venv\Scripts\activate
pip install pyotp
if %errorlevel% neq 0 (
    echo install pyotp fail
    pause
    exit /b
)
pip install playwright
if %errorlevel% neq 0 (
    echo install playwright fail
    pause
    exit /b
)
pip install asyncio
if %errorlevel% neq 0 (
    echo install asyncio fail
    pause
    exit /b
)
REM Install brower
python -m playwright install
REM  Run OTPDe.py
echo Run OTPDe.py...
python OTPDe.py
if %errorlevel% neq 0 (
    echo Run OTPDe.py fail
)
REM python RunPlaywright.py
python RunPlaywright.py
if %errorlevel% neq 0 (
    echo Run RunPlaywright.py fail
)
REM Keep the window opening then you can view the result
pause