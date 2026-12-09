# Privacidade nos recursos de IA do Controle de Gastos

Versão do termo: **2026-12-08**

Este documento explica, em linguagem simples, o que acontece com os seus dados quando você usa os recursos de inteligência artificial do Controle de Gastos, como o chat "Pergunte sobre seus gastos" e a sugestão de categoria na importação do extrato.

## 1. Os recursos de IA são opcionais

A IA só é usada depois que você aceita este termo. Você pode desligá-la a qualquer momento, e o restante do aplicativo continua funcionando normalmente.

## 2. O que é enviado ao provedor de IA

Para responder a uma pergunta no chat, enviamos ao provedor de IA:

- a sua pergunta;
- o total que você gastou nos últimos 3 meses;
- o total gasto em cada categoria;
- a sua renda mensal e a sua meta de economia mensal, se você as cadastrou.

Para sugerir a categoria dos gastos de um extrato importado, enviamos:

- a descrição de cada gasto que o seu histórico não conseguiu categorizar (por exemplo, "Posto Hum"), **sem valor e sem data**;
- os nomes das suas categorias;
- alguns exemplos de gastos antigos seus com a categoria escolhida (descrição e categoria), para a IA seguir o seu padrão.

Gastos com a mesma descrição de um gasto antigo são categorizados pelo seu histórico, sem passar pela IA.

## 3. O que é mascarado antes do envio

Se a sua pergunta ou a descrição de um gasto tiver CPF, e-mail ou número de telefone, esses dados são trocados por marcadores como `[CPF]`, `[EMAIL]` e `[TELEFONE]` antes de saírem dos nossos servidores. O provedor de IA nunca recebe esses números.

O mascaramento é automático e cobre os formatos mais comuns. Ainda assim, evite escrever dados pessoais de terceiros nas perguntas.

## 4. O que nunca é enviado

- o seu nome, o seu e-mail de login e a sua senha;
- dados bancários;
- os valores e as datas de cada gasto (no chat vão apenas os totais; na categorização, apenas as descrições).

## 5. Quem é o provedor de IA

Usamos a API Gemini, do Google, no plano gratuito. Nesse plano, o Google informa que o conteúdo enviado pode ser usado para melhorar os produtos dele. Por isso enviamos só o necessário e mascaramos os dados pessoais citados acima.

## 6. O que guardamos e por quanto tempo

- **Registros de uso:** para controlar custos e o limite diário de perguntas, guardamos, para cada chamada à IA, a data, o tipo de uso, o modelo, a quantidade de tokens, o tempo de resposta e se houve erro. **Não guardamos o texto da sua pergunta nem da resposta.** Esses registros são apagados automaticamente depois de **90 dias**.
- **Sugestões de categoria:** ao confirmar uma importação, guardamos a descrição do gasto (mascarada), a categoria sugerida e a categoria que você escolheu. Isso mede se as sugestões estão ajudando e serve para melhorá-las. Esses registros também são apagados automaticamente depois de **90 dias**.
- **Consentimento:** guardamos a data e a versão do termo que você aceitou, enquanto ele estiver ativo. Ao desligar a IA, esse registro é apagado.

## 7. Limite de uso

Cada usuário pode receber um número limitado de respostas da IA a cada 24 horas. O limite protege o serviço para todos os usuários.

## 8. Mudanças neste termo

Se este termo mudar, a versão acima também muda, e pediremos o seu aceite novamente antes de usar a IA.

## 9. Como desligar a IA

No próprio chat, use a opção **"Desligar a IA"**. Você pode ligá-la de novo quando quiser, aceitando o termo outra vez.
