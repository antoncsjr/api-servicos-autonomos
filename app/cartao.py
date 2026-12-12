"""
Comandos do cartão de crédito (rodar no servidor, com o .env de produção):

    python -m app.cartao antecipacao ligar      -> liga a antecipação automática no Asaas
    python -m app.cartao antecipacao desligar   -> desliga
    python -m app.cartao taxa 80                -> mostra quanto o cliente paga no cartão

Por que a antecipação? No cartão de crédito, o dinheiro só cai na conta ~32 dias
depois. Com a antecipação automática, o Asaas adianta em até 2 dias úteis (cobrando
CARTAO_ANTECIPACAO_PERCENTUAL, que já está na taxa do cartão paga pelo cliente).
Assim o profissional recebe na conclusão do serviço, como no Pix, e o Home In Work
não precisa de capital de giro. Ligue o cartão no app (CARTAO_LIGADO=1) só DEPOIS
que o Asaas liberar a antecipação na sua conta.
"""
import sys
from decimal import Decimal

from app import config
from app.pagamentos import ErroProvedor, calcular_valores, provedor_atual, taxa_do_cartao


def main(argumentos: list[str]) -> int:
    if argumentos[:1] == ["taxa"] and len(argumentos) == 2:
        preco = Decimal(argumentos[1].replace(",", "."))
        taxa = taxa_do_cartao(preco)
        _, taxa_app, prestador = calcular_valores(preco)
        print(f"Serviço: R$ {preco:.2f}")
        print(f"Cliente paga no cartão: R$ {preco + taxa:.2f} (taxa do cartão R$ {taxa:.2f})")
        print(f"Home In Work: R$ {taxa_app:.2f} | profissional recebe: R$ {prestador:.2f}")
        return 0
    if argumentos[:1] == ["antecipacao"] and argumentos[1:] in (["ligar"], ["desligar"]):
        if config.PROVEDOR_PAGAMENTO != "asaas":
            print("PROVEDOR_PAGAMENTO não é o Asaas: nada a fazer.")
            return 1
        try:
            resposta = provedor_atual().ligar_antecipacao(argumentos[1] == "ligar")
        except ErroProvedor as erro:
            print(f"O Asaas recusou: {erro}")
            print("Confirme com o seu gerente se a antecipação já está liberada na conta.")
            return 1
        print("Antecipação automática:", "LIGADA" if resposta.get("creditCardAutomaticEnabled") else "desligada")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
