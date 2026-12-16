## Descrição
Resuma a alteração e explique por que ela é necessária.

Use uma Issue para relatar um problema, sugerir uma contribuição ou discutir uma proposta antes da implementação. Este modelo é para Pull Requests com alterações prontas.

Fixes # (issue, if applicable)

## Tipo de contribuição (selecione o que se aplica)
- [ ] Correção de bug
- [ ] Nova funcionalidade ou melhoria
- [ ] Alteração incompatível (breaking change)
- [ ] Documentação ou manutenção
- [ ] Inclusão ou atualização de plugin/entrada no registry

## Testes e validações
Descreva os testes e as validações executados que se aplicam a esta alteração.

## Checklist condicional — marque apenas os itens aplicáveis
- [ ] Se esta PR adiciona ou altera um plugin Bash, revisei manualmente o código e suas permissões conforme o [modelo de confiança](https://github.com/Korv-LabsOFC/karnel-plugins/blob/main/README.md#modelo-de-confiança): o plugin executa com as permissões do usuário e não tem sandbox real.
- [ ] Se esta PR altera scripts em `plugins/*/commands/*.sh`, executei `bash -n plugins/*/commands/*.sh` e `shellcheck plugins/*/commands/*.sh` a partir da raiz do repositório.
- [ ] Se esta PR altera o payload de um plugin, atualizei a versão seguindo SemVer e recalculei o checksum; atualizei também a entrada do registry quando aplicável, conforme o [contrato do plugin](https://github.com/Korv-LabsOFC/karnel-plugins/blob/main/README.md#contrato-do-plugin) e o guia de [atualização do manifesto](https://github.com/Korv-LabsOFC/karnel-plugins/blob/main/CONTRIBUTING.md#atualizar-o-manifesto).
- [ ] Se esta PR altera `registry.json`, executei `python3 scripts/validate_registry.py --offline` e conferi a validação remota da CI, conforme as instruções para [adicionar ao registry](https://github.com/Korv-LabsOFC/karnel-plugins/blob/main/CONTRIBUTING.md#adicionar-ao-registry).
- [ ] Se a alteração exige documentação correspondente, atualizei os documentos relacionados.
