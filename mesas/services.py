"""Regras de negócio do app mesas.

Aqui ficam as operações que mudam o estado do sistema seguindo as regras do
plano (nota "09 - Plano de execução", seção "Regras de negócio"):

- entrar numa mesa (confirmado se houver vaga, senão lista de espera);
- sair de uma mesa (e promover o primeiro da espera, por `criado_em`);
- verificar conflito de espaço/horário ao criar uma mesa;
- fazer check-in (só confirmado, token correto, dentro da janela de horário).

Por que um módulo separado, e não métodos nos modelos ou nas views:
- as views ficam finas: recebem a requisição, chamam um serviço e
  renderizam a resposta (HTML completo ou parcial HTMX);
- a mesma regra serve à view, ao admin, ao comando `seed_demo` e aos testes;
- os testes (em mesas/tests/) chamam estas funções diretamente, sem tela.

Convenção: funções simples que recebem objetos (ex.: `entrar_na_mesa(mesa,
usuario)`), usam `transaction.atomic()` quando alteram mais de um registro e
levantam uma exceção (ex.: `MesaLotada`) quando a regra é violada.
Consultas e cálculos sem efeito colateral (ex.: custo por pessoa, vagas
restantes) podem ficar como métodos/propriedades dos próprios modelos.
"""
