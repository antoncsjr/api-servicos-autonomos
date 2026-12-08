"""
Conferência de CPF e CNPJ (os dígitos verificadores).

Serve para o CPF do pagamento (cliente) e para o CPF/CNPJ da conta de
recebimento (profissional). Os dois vão só para o Asaas: a API confere o
formato antes, para não mandar um número com erro de digitação.
"""
import re


def so_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto)


def cpf_valido(cpf: str) -> bool:
    if len(cpf) != 11 or cpf == cpf[0] * 11:  # 111.111.111-11 passa na conta, mas não existe
        return False
    for tamanho in (9, 10):
        soma = sum(int(cpf[i]) * (tamanho + 1 - i) for i in range(tamanho))
        digito = (soma * 10) % 11 % 10
        if digito != int(cpf[tamanho]):
            return False
    return True


def cnpj_valido(cnpj: str) -> bool:
    if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
        return False
    for tamanho in (12, 13):
        pesos = list(range(tamanho - 7, 1, -1)) + list(range(9, 1, -1))
        soma = sum(int(cnpj[i]) * pesos[i] for i in range(tamanho))
        digito = 0 if soma % 11 < 2 else 11 - soma % 11
        if digito != int(cnpj[tamanho]):
            return False
    return True


def normalizar_cpf(texto: str) -> str:
    """'529.982.247-25' -> '52998224725'. ValueError se não for um CPF válido."""
    numeros = so_digitos(texto)
    if not cpf_valido(numeros):
        raise ValueError("CPF inválido. Confira os números.")
    return numeros


def normalizar_cpf_ou_cnpj(texto: str) -> str:
    """Aceita os dois (o profissional pode ser pessoa física ou ter MEI/empresa)."""
    numeros = so_digitos(texto)
    if len(numeros) == 11 and cpf_valido(numeros):
        return numeros
    if len(numeros) == 14 and cnpj_valido(numeros):
        return numeros
    raise ValueError("CPF ou CNPJ inválido. Confira os números.")
