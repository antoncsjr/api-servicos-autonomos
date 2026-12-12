"""
Textos dos Termos de Uso e da Política de Privacidade, num lugar só.

Por que aqui e não no app? Porque eles aparecem em DOIS lugares:
  - no app (tela "Termos", antes do cadastro), que busca em GET /privacidade;
  - nas páginas públicas /termos e /politica-de-privacidade, que as lojas
    (App Store e Google Play) pedem como link no cadastro do app.
Se cada lugar tivesse a sua cópia, um dia uma mudaria (a taxa, por exemplo) e a
outra não. Mudou algo aqui? Suba config.VERSAO_TERMOS para avisar as pessoas.
"""

# As regras principais do Home In Work, em linguagem simples
REGRAS_DE_USO = [
    "Você precisa ter 18 anos ou mais. A conta é pessoal: com ela você contrata e, se quiser, oferece serviços.",
    "O cliente paga pelo app depois que o profissional aceita. O valor fica guardado pelo Home In Work e só é "
    "liberado ao profissional quando o serviço é concluído.",
    "O serviço começa quando o profissional digita o código que aparece no app do cliente. Passe o código só "
    "pessoalmente.",
    "Quando o profissional termina, o cliente tem 48 horas para confirmar ou contar um problema. Sem resposta, o "
    "pedido é concluído e o pagamento liberado.",
    "Se o cliente contestar, precisa explicar o motivo. O pagamento fica retido até cliente e profissional se "
    "acertarem, ou até a nossa equipe analisar os horários registrados, o motivo e a conversa.",
    "O Home In Work fica com uma taxa de 3,5% sobre cada serviço (mínimo de R$ 2,50), descontada do valor que o "
    "profissional recebe. O profissional vê o valor exato antes de aceitar.",
    "No pagamento com cartão de crédito ou débito, o cliente paga também a taxa do cartão, que cobre o custo do "
    "intermediador de pagamento. Ela aparece antes de pagar e não muda o valor que o profissional recebe. No Pix ou "
    "no boleto não há essa taxa.",
    "Se o cliente contestar uma compra no banco do cartão (chargeback) e o banco devolver o dinheiro a ele, o "
    "valor que o profissional já recebeu por aquele pedido é descontado dos próximos repasses dele. Antes disso, o "
    "Home In Work defende o profissional com as provas do pedido (código de início, confirmação, chat e fotos).",
    "Quando o serviço é concluído, o valor vai para a conta de recebimento do profissional, aberta no nome dele no "
    "intermediador de pagamento (Asaas). Ele vê o saldo e transfere para o banco por lá.",
    "Pague só pelo app. Pagamentos feitos por fora não têm a proteção do Home In Work.",
    "É proibido anunciar serviço falso, contratar o próprio serviço, ofender outras pessoas no chat ou usar o app "
    "para algo ilegal. A conta pode ser suspensa.",
]

# Cada dado que guardamos e PARA QUÊ (LGPD, art. 9º: informação clara antes do consentimento)
DADOS_COLETADOS = {
    "nome": "Identificar você no app e nas avaliações.",
    "email": "Login e comunicação sobre sua conta.",
    "telefone": "Contato entre cliente e prestador, só quando existe um pedido entre eles.",
    "cidade_e_estado": (
        "Mostrar trabalhos e profissionais da sua região. Quem oferece serviços é encontrado por eles; "
        "quem contrata mostra ao profissional de onde vem o pedido. O endereço completo só é pedido em cada pedido."
    ),
    "localizacao_aproximada": (
        "Opcional. Se você ativar \"aparecer na busca por distância\", guardamos onde você está "
        "ARREDONDADO a cerca de 1 km (nunca o endereço) para clientes perto acharem você; eles veem só "
        "\"a 3 km\". Ao buscar \"perto de mim\", sua posição é usada só naquela busca e não é guardada. "
        "Você desliga quando quiser e ela é apagada."
    ),
    "endereco_do_pedido": "Indicar ao prestador onde o serviço será feito. Visível só para ele.",
    "fotos_de_trabalhos": "Portfólio público do prestador.",
    "foto_de_perfil": "Opcional. Mostrar o rosto do prestador no perfil público, para gerar confiança.",
    "avaliacoes": "Ajudar outros clientes a escolher. Exibidas apenas com o seu nome.",
    "mensagens_do_chat": (
        "Combinar o serviço. Visíveis só para o cliente e o prestador do pedido. "
        "Se houver uma disputa sem acordo, a equipe do Home In Work lê a conversa daquele pedido "
        "para decidir. Ao excluir a conta, o texto das suas mensagens é apagado."
    ),
    "contestacoes": (
        "Motivo, resposta e fotos de uma contestação: provas para resolver a disputa. Visíveis para o "
        "cliente e o prestador do pedido e, se não houver acordo, para a equipe que decide o caso."
    ),
    "avisos_e_celular": (
        "Avisar você sobre seus pedidos (novo pedido, aceite, pagamento, mensagem nova). "
        "Se você permitir notificações, guardamos o endereço de push do celular; ele é apagado "
        "quando você sai da conta naquele aparelho. O aviso vai pelos servidores da Expo e da "
        "Apple/Google, por isso nunca leva endereço, telefone ou o texto do chat."
    ),
    "denuncias_e_bloqueios": (
        "Proteger as pessoas que usam o app. Quem você bloqueia não é avisado. Quando você denuncia, "
        "só a equipe do Home In Work vê, e a pessoa denunciada nunca fica sabendo quem foi. Denúncias "
        "são guardadas mesmo após a exclusão de uma conta, para a segurança de outros usuários."
    ),
    "favoritos": (
        "Guardar os profissionais que você salvou, para você achar de novo. Só você vê a sua lista, "
        "e o profissional não é avisado."
    ),
    "pagamentos": (
        "Valor, taxa e situação do pagamento de cada pedido (guardados por obrigação fiscal). "
        "Dados de cartão e Pix ficam só com o intermediador de pagamento (Asaas): o Home In Work não "
        "os recebe. Para cobrar, o intermediador exige seu nome e CPF: o CPF vai direto para ele e o "
        "Home In Work guarda só o número do seu cadastro lá."
    ),
    "conta_de_recebimento": (
        "Para quem presta serviços: o dinheiro vai para uma conta de recebimento em seu nome no "
        "intermediador (Asaas). Para abrir, ele exige CPF ou CNPJ, nascimento, renda e endereço: esses "
        "dados vão direto para ele, e o Home In Work guarda só o número da conta e a situação da análise."
    ),
    # LGPD, art. 33: transferência internacional precisa ser informada
    "onde_seus_dados_ficam": (
        "Os dados do app ficam em servidores de empresas de nuvem contratadas pelo Home In Work, que podem "
        "estar fora do Brasil, principalmente nos Estados Unidos: a hospedagem do app e do banco de dados, o "
        "armazenamento das fotos, o envio de e-mails e o envio de notificações (Expo, Apple e Google). Por "
        "isso, existe transferência internacional de dados (LGPD, art. 33). Só usamos empresas que se "
        "comprometem por contrato a proteger os dados com segurança e a usá-los apenas para prestar o "
        "serviço ao Home In Work, nunca para fins próprios. Os pagamentos ficam no Brasil, com o Asaas."
    ),
}

# Os direitos da pessoa (LGPD, art. 18) e onde exercer cada um
DIREITOS = [
    ("Ver e corrigir seus dados", "No app: Perfil › Dados pessoais"),
    ("Baixar uma cópia de tudo (portabilidade)", "No app: Perfil › Privacidade e dados"),
    ("Excluir sua conta", "No app: Perfil › Privacidade e dados, ou pela página /conta/excluir, sem precisar do app"),
]
