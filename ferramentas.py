"""
Acha a AWS CLI e a SAM CLI mesmo quando o PATH do terminal não foi atualizado.

Por que isso existe: no Windows, o winget instala o programa e escreve o
caminho no registro, mas um terminal que já estava aberto continua com o PATH
antigo. Às vezes nem abrir um terminal novo resolve — só depois de sair e
entrar da conta. O resultado é a mensagem "'sam' não é reconhecido" logo
depois de o winget dizer que instalou.

A busca acontece em três etapas, nesta ordem:
  1. o PATH do processo (o jeito normal);
  2. o PATH de verdade, lido do registro do Windows — é onde o winget escreveu;
  3. os lugares onde esses programas costumam ser instalados.

Quando encontra fora do PATH, ela avisa e acrescenta ao PATH do processo, para
os comandos seguintes funcionarem sem você mexer em nada.
"""
import os
import shutil
import sys

# Onde cada programa costuma estar instalado, quando não está no PATH.
LUGARES = {
    "aws": [
        r"C:\Program Files\Amazon\AWSCLIV2\aws.exe",
        r"C:\Program Files (x86)\Amazon\AWSCLIV2\aws.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Amazon\AWSCLIV2\aws.exe"),
        "/usr/local/bin/aws", "/opt/homebrew/bin/aws", "/usr/bin/aws",
    ],
    "sam": [
        r"C:\Program Files\Amazon\AWSSAMCLI\bin\sam.cmd",
        r"C:\Program Files (x86)\Amazon\AWSSAMCLI\bin\sam.cmd",
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\Amazon\AWSSAMCLI\bin\sam.cmd"),
        "/usr/local/bin/sam", "/opt/homebrew/bin/sam",
    ],
    "psql": [
        r"C:\Program Files\PostgreSQL\17\bin\psql.exe",
        r"C:\Program Files\PostgreSQL\16\bin\psql.exe",
        r"C:\Program Files\PostgreSQL\15\bin\psql.exe",
        "/usr/local/bin/psql", "/opt/homebrew/bin/psql", "/usr/bin/psql",
    ],
    "bash": [r"C:\Program Files\Git\bin\bash.exe"],
}

INSTALAR = {
    "aws": ("winget install --id Amazon.AWSCLI -e", "brew install awscli"),
    "sam": ("winget install Amazon.SAM-CLI", "brew install aws-sam-cli"),
    "psql": ("winget install PostgreSQL.PostgreSQL.16", "brew install libpq"),
}


def _path_do_registro():
    """Lê o PATH real do Windows (máquina + usuário). É onde o winget escreve."""
    if os.name != "nt":
        return []
    try:
        import winreg
    except ImportError:
        return []
    pedacos = []
    for raiz, chave in (
        (winreg.HKEY_LOCAL_MACHINE,
         r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        (winreg.HKEY_CURRENT_USER, "Environment"),
    ):
        try:
            with winreg.OpenKey(raiz, chave) as k:
                valor, _ = winreg.QueryValueEx(k, "Path")
                pedacos += [os.path.expandvars(p) for p in valor.split(os.pathsep) if p]
        except OSError:
            pass
    return pedacos


_registro = None


def achar(programa, obrigatorio=True, silencioso=False):
    """Devolve o caminho do programa, ou None. Acrescenta ao PATH se achar fora."""
    global _registro

    caminho = shutil.which(programa)
    if caminho:
        return caminho

    # 2) o PATH de verdade, do registro
    if _registro is None:
        _registro = _path_do_registro()
    for pasta in _registro:
        for sufixo in ("", ".cmd", ".exe", ".bat"):
            tentativa = os.path.join(pasta, programa + sufixo)
            if os.path.isfile(tentativa):
                return _adotar(tentativa, programa, silencioso)

    # 3) os lugares conhecidos
    for tentativa in LUGARES.get(programa, []):
        if os.path.isfile(tentativa):
            return _adotar(tentativa, programa, silencioso)

    if obrigatorio:
        win, mac = INSTALAR.get(programa, ("", ""))
        print(f"\n[X] {programa} não encontrado — nem no PATH, nem nos lugares "
              f"onde ele costuma ser instalado.\n")
        if win:
            print(f"    Instale:  Windows: {win}")
            print(f"              Mac:     {mac}\n")
        print("    Se você JÁ instalou e mesmo assim aparece isto, o instalador")
        print("    pôs em um lugar diferente. Descubra onde com:\n")
        if os.name == "nt":
            print(f'      Get-ChildItem "C:\\Program Files","$env:LOCALAPPDATA\\Programs" '
                  f'-Recurse -Filter {programa}.* -ErrorAction SilentlyContinue | '
                  f'Select-Object -First 3 FullName\n')
            print("    e acrescente a pasta ao PATH desta janela:\n")
            print('      $env:Path += ";CAMINHO\\DA\\PASTA"\n')
        else:
            print(f"      which -a {programa}  ou  find / -name {programa} 2>/dev/null | head\n")
        sys.exit(1)
    return None


def _adotar(caminho, programa, silencioso):
    pasta = os.path.dirname(caminho)
    if pasta not in os.environ.get("PATH", "").split(os.pathsep):
        os.environ["PATH"] = pasta + os.pathsep + os.environ.get("PATH", "")
    if not silencioso:
        print(f"[i] {programa} não estava no PATH desta janela. "
              f"Achei em:\n    {caminho}")
    return caminho
