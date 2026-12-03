# HERMES V1: pacote de validação

**Estado: candidato parcial, não pronto para produção.** Este pacote parte de
`561e246`, na branch `hermes/live-economic-integration` do PR #1. Não altera
o HTML, CSS, JavaScript público nem o workflow de deployment. O ZIP mantém os
caminhos do repositório, incluindo `.github/workflows/`. Não inclui credenciais,
pesos do modelo ou dados de fornecedores recolhidos durante os testes.

## O que foi validado

- 92 testes offline, incluindo compatibilidade com o motor existente.
- Recolha oficial no computador de testes: 520 observações BLS/ONS, 585
  observações adicionais de emprego, PIB e Bank Rate no Reino Unido, e 50
  observações de Eurostat, BCE e Statistics Bureau of Japan. Uma data de
  observação ou de entrada em vigor não é a hora de um anúncio.
- Replay do comunicado BLS USDL-25-0174, com os bytes originais verificados
  por SHA-256. A série é CPI-U mensal com ajuste sazonal. Este replay confirma
  a edição e o valor publicado, não o consenso nem o movimento do mercado.
- A rotina de publicação existente produziu 180 referências a notícias não
  verificadas a partir de 13 fontes RSS acessíveis; essas referências foram
  aceites pelo arquivo local de 30 dias. Não houve deployment.
- O adaptador experimental de IA executou o modelo Qwen2.5 0.5B Instruct Q4_K_M
  com llama.cpp b12948, dois threads, cerca de 1,3 s e 593 MiB de pico RSS no
  teste de triagem. Um teste livre anterior não cumpriu o formato pedido e
  misturou idiomas; por isso a versão experimental só pode devolver uma
  sugestão pré-definida ou abster-se. Não está integrada na publicação.
- O piloto de BTC recebeu cinco observações reais, a um minuto, e o motor
  conseguiu importar o CSV sem confundir a taxa composta com uma transação.
- As divergências podem ligar outros comunicados oficiais fornecidos à mesma
  execução. Sobreposição temporal é pista, não prova de causalidade.

## Reproduzir

Executar a partir da raiz do repositório:

```sh
python -m unittest discover -s tests -v
python -m engine.live_economic_data --fetch-official-observations --output /tmp/official.json
python -m engine.uk_observations --output /tmp/uk.json
python -m engine.international_observations --output /tmp/international.json

python -m engine.verified_releases \
  --bls-cpi-url https://www.bls.gov/news.release/archives/cpi_02122025.htm \
  --archive-gzip tests/fixtures/live_economic/bls-cpi-02122025.html.gz \
  --archive-sha256 f10245cf69dc14d8d05398fe68b4b5d50f9a1f4b00dc87ae3a40ec447d12864e \
  --output /tmp/hermes-releases.json
python -m engine.live_economic_data --releases /tmp/hermes-releases.json --output /tmp/hermes-events.json
```

Para manutenção no GitHub, aplicar sobre o PR #1 sem substituir trabalho mais
recente, rever o diff e consultar **HERMES Official Economic Evidence Test**
e **HERMES International Observations Test**. Os workflows de diagnóstico não
publicam o site. O primeiro testa separadamente a disponibilidade do arquivo
BLS: o runner do GitHub recebeu HTTP 403 numa execução anterior. A revisão
deste ZIP ainda não foi executada pelo GitHub Actions.

### Ferramentas experimentais, desativadas por omissão

- `engine.market_coinmetrics`: BTCUSD composto, não preço de uma bolsa nem
  cotação executável. Opt-in explícito de investigação não comercial. A
  janela intradiária gratuita é curta. Não usar os valores num site público
  até confirmar as condições aplicáveis ao uso real do projeto.
- `engine.gdelt_discovery`: só referências, sem conteúdo de artigos, sem
  corroboração e sem escrita em Pages. GDELT devolveu HTTP 503 no teste ao vivo;
  o processamento foi testado offline e não se assume que está operacional.
- `engine.rolling_archive`: aceita `--current` e, a partir da segunda execução,
  `--prior` com o arquivo anterior. Limita tamanho e retenção e rejeita
  snapshots sem recolha bem-sucedida. Falta persistir a passagem do arquivo
  entre execuções na produção.
- `engine.model_advisory`: recebe `--input`, `--runtime`, `--model` e
  `--output` locais. Usa apenas inferência CPU, sem API. O modelo oficial foi
  descarregado da revisão `9217f5db79a29953eb74d5343926648285ec7e67`, ficheiro
  `qwen2.5-0.5b-instruct-q4_k_m.gguf`, SHA-256
  `74a4da8c9fdbcd15bd1f6d01d621410d31c6fc00986f5eb687824e7b93d7a9db`.
  O binário oficial de llama.cpp b12948 para Ubuntu x64 foi obtido de
  https://github.com/ggml-org/llama.cpp/releases/tag/b12948 e o arquivo tem
  SHA-256 `27b7dc99d1a8b3a896588328c41c5f16fa67dc9386304162468f2cd6507f70b8`.
  Medições locais, não um benchmark de GitHub Actions nem de qualidade em produção.

## O que impede declarar a V1 completa

1. **Consenso:** não foi validado um fornecedor universal gratuito que permita
   a recolha automatizada e utilização em Pages. Os CSV exigem fonte e um
   instantâneo anterior ao anúncio. As estimativas do modelo não substituem consenso.
2. **Mercados:** taxas de referência diárias do BCE cobrem quatro pares cambiais,
   não janelas intradiárias. Coin Metrics é um piloto de BTC com limitações
   históricas. Ouro e Nasdaq-100 continuam sem fonte intradiária autorizada
   para este uso. Não substituir silenciosamente o instrumento por um ETF,
   futuro, CFD ou índice diferente.
3. **Validação de ponta a ponta:** faltam cotações intradiárias e consenso
   verificáveis do mesmo anúncio histórico. O teste com esses dois componentes
   usa dados sintéticos e não demonstra uma reação real.
4. **Cobertura e produção:** faltam calendários globais e versões originais dos
   anúncios fora do caso BLS demonstrado, corroboração de notícias generalizada,
   qualificação da IA, retenção persistente e publicação autónoma testada.

## Referências dos fornecedores

- [Eurostat, série HICP](https://ec.europa.eu/eurostat/databrowser/product/view/prc_hicp_minr)
  e [Statistics Bureau of Japan, resultados CPI](https://www.stat.go.jp/data/cpi/1.html).
- [BCE, taxas de referência](https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html).
- [Coin Metrics, taxas de referência e limites Community](https://github.com/coinmetrics/product-docs/blob/master/docs/market-data/reference-rates-overview/reference_rate.md)
  e [licença de arquivos públicos de dados](https://github.com/coinmetrics/data/blob/master/LICENSE).
- [Forex Factory, regras de utilização](https://www.forexfactory.com/notices)
  e [Trading Economics, planos de API](https://tradingeconomics.com/api/pricing.aspx).
- [LBMA, preços e licenciamento](https://www.lbma.org.uk/prices-and-data/lbma-precious-metal-prices).
- [GDELT DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/)
  e [modelo oficial Qwen](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF).
