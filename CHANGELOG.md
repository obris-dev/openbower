# Changelog

## [0.0.19](https://github.com/obris-dev/openbower/compare/v0.0.18...v0.0.19) (2026-12-20)


### Bug fixes

* **core:** lock Django at 6.1.4 for its security fixes ([#195](https://github.com/obris-dev/openbower/issues/195)) ([6eebcb0](https://github.com/obris-dev/openbower/commit/6eebcb016f9368755f9d0e4e1c8be71cb13d7f7c))
* **web:** lift build tooling's transitive deps to their patched lines ([#196](https://github.com/obris-dev/openbower/issues/196)) ([c56cd0b](https://github.com/obris-dev/openbower/commit/c56cd0b8a85ef0dc8508460cada1b1886c3319cc))

## [0.0.18](https://github.com/obris-dev/openbower/compare/v0.0.17...v0.0.18) (2026-12-19)


### Features

* **core:** a push skips keys the sheet no longer has and names them ([#194](https://github.com/obris-dev/openbower/issues/194)) ([265541b](https://github.com/obris-dev/openbower/commit/265541b67fa14210bf750600cd0db6105b6bf50c))
* **web:** a cookie choice on the marketing site ([#191](https://github.com/obris-dev/openbower/issues/191)) ([092c08b](https://github.com/obris-dev/openbower/commit/092c08b7bdf6be725a6d240e32960a428d83af34))

## [0.0.17](https://github.com/obris-dev/openbower/compare/v0.0.16...v0.0.17) (2026-12-03)


### Features

* **telemetry:** server-side usage telemetry for self-hosted installs and the hosted app ([#188](https://github.com/obris-dev/openbower/issues/188)) ([e3e52bd](https://github.com/obris-dev/openbower/commit/e3e52bdcbc3ae7d6dc8822d233c74e591d340070))
* **web:** browser usage analytics where the build carries a key ([#189](https://github.com/obris-dev/openbower/issues/189)) ([21456d4](https://github.com/obris-dev/openbower/commit/21456d429e6eac601c34d08a387798ba0a763e98))

## [0.0.16](https://github.com/obris-dev/openbower/compare/v0.0.15...v0.0.16) (2026-12-02)


### Features

* **sheets:** edit an unconfirmed answer before using it ([#182](https://github.com/obris-dev/openbower/issues/182)) ([10ab96f](https://github.com/obris-dev/openbower/commit/10ab96fedd4f85cdd60ca4d35e94efbe0dac61d1))
* **sheets:** read and edit long values in place, agent answers in their details ([#184](https://github.com/obris-dev/openbower/issues/184)) ([c56061d](https://github.com/obris-dev/openbower/commit/c56061dc243cc7da9f733f2d244187fc4404bdf6))
* **sheets:** select a range of cells to copy, paste or clear ([#185](https://github.com/obris-dev/openbower/issues/185)) ([578be91](https://github.com/obris-dev/openbower/commit/578be91393d0c53ac36549da8af7d0f93b4d24e2))

## [0.0.15](https://github.com/obris-dev/openbower/compare/v0.0.14...v0.0.15) (2026-11-30)


### Features

* **sheets:** a Checkbox column type ([#180](https://github.com/obris-dev/openbower/issues/180)) ([9d18c98](https://github.com/obris-dev/openbower/commit/9d18c98fbe6ca31857feef6a00457f551bffd0ba))

## [0.0.14](https://github.com/obris-dev/openbower/compare/v0.0.13...v0.0.14) (2026-11-28)


### Features

* **sheets:** edit an AI column, a progress-only fill tracker, and clearing cells ([#175](https://github.com/obris-dev/openbower/issues/175)) ([2a50a67](https://github.com/obris-dev/openbower/commit/2a50a676d7d082db31e4d9dfc3dcb29234912516))


### Bug fixes

* **sheets:** close a webhook send whose row is no longer complete, never re-park it ([#178](https://github.com/obris-dev/openbower/issues/178)) ([8a3450e](https://github.com/obris-dev/openbower/commit/8a3450e195d3bbf3e302c3f96d4bd40670f41f65))

## [0.0.13](https://github.com/obris-dev/openbower/compare/v0.0.12...v0.0.13) (2026-11-19)


### Features

* **agents:** a run asks only for what the row lacks, told the rest as facts ([#170](https://github.com/obris-dev/openbower/issues/170)) ([8a5c077](https://github.com/obris-dev/openbower/commit/8a5c0778986cdff4769ed35588296badc4bdbd5e))
* **sheets:** show unconfirmed answers, with a docked cell details panel ([#169](https://github.com/obris-dev/openbower/issues/169)) ([b536053](https://github.com/obris-dev/openbower/commit/b5360538c092797a708281ef49915187f506641f))

## [0.0.12](https://github.com/obris-dev/openbower/compare/v0.0.11...v0.0.12) (2026-11-17)


### Features

* **signals:** custom signals, fed by your own sender ([#168](https://github.com/obris-dev/openbower/issues/168)) ([840fe7e](https://github.com/obris-dev/openbower/commit/840fe7e18ceceb10497f3557c35de209106f8cdc))


### Bug fixes

* **sheets:** a push rides the bus as sent, and one too big is a 413 ([#160](https://github.com/obris-dev/openbower/issues/160)) ([c5ba782](https://github.com/obris-dev/openbower/commit/c5ba782215adc46e53be3f7178d178dcb94a9136))
* **sheets:** prune the ingest inbox by age, as its model promised ([#155](https://github.com/obris-dev/openbower/issues/155)) ([d13ac18](https://github.com/obris-dev/openbower/commit/d13ac1805cef42c8b70a771a21fe9af7b4a329e8))

## [0.0.11](https://github.com/obris-dev/openbower/compare/v0.0.10...v0.0.11) (2026-11-13)


### Features

* **sheets:** a log's write rules, immutable columns and FIFO runs ([#141](https://github.com/obris-dev/openbower/issues/141)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **sheets:** a signal's sheet reads like a log ([#148](https://github.com/obris-dev/openbower/issues/148)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **sheets:** autofill is the sheet's, with an Autofill button on every sheet ([#149](https://github.com/obris-dev/openbower/issues/149)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **sheets:** the log kind, newest first, with a time window ([#140](https://github.com/obris-dev/openbower/issues/140)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **signals:** a log's lifecycle, its listener and the Create-log routes ([#143](https://github.com/obris-dev/openbower/issues/143)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **signals:** a signal's settings page ([#151](https://github.com/obris-dev/openbower/issues/151)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **signals:** Create signal, with a live preview of recent rounds ([#147](https://github.com/obris-dev/openbower/issues/147)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **signals:** logs fill themselves from their listener's matches ([#144](https://github.com/obris-dev/openbower/issues/144)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **signals:** the account's sync key and a client that acts with it ([#142](https://github.com/obris-dev/openbower/issues/142)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **signals:** the Signals tab, and home lists every sheet ([#146](https://github.com/obris-dev/openbower/issues/146)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))


### Bug fixes

* **resource_server:** the tokeninfo miss budget is a DRF throttle that starts over each minute ([#145](https://github.com/obris-dev/openbower/issues/145)) ([63b4d3d](https://github.com/obris-dev/openbower/commit/63b4d3d5a97717b9352db359eb9852b40d74c0d1))
* **ui:** a popover menu's rows show focus as the wash, not the browser's outline ([#152](https://github.com/obris-dev/openbower/issues/152)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **web:** not-found pages offer Back to home ([#150](https://github.com/obris-dev/openbower/issues/150)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))


### Refactoring

* Discover is removed, and sign-in asks for the profile and signals scopes only ([#139](https://github.com/obris-dev/openbower/issues/139)) ([c69ce06](https://github.com/obris-dev/openbower/commit/c69ce0615937a08e56c5bbb16bbbc94e2d3683b7))
* **web:** sheets at /sheets, with /lists redirected ([#137](https://github.com/obris-dev/openbower/issues/137)) ([e892310](https://github.com/obris-dev/openbower/commit/e892310e5fc977b78891d1974d68b26512fa0cec))

## [0.0.10](https://github.com/obris-dev/openbower/compare/v0.0.9...v0.0.10) (2026-11-11)


### Refactoring

* the wire and API say sheet, with /v1/lists kept for API keys ([#134](https://github.com/obris-dev/openbower/issues/134)) ([883d5e8](https://github.com/obris-dev/openbower/commit/883d5e8f17af821bbd503449e1801d920fa1c31c))

## [0.0.9](https://github.com/obris-dev/openbower/compare/v0.0.8...v0.0.9) (2026-11-10)


### Features

* **core:** sheets all the way down: the app, its tables, stored job payloads and topics say sheet (upgrade with the app stopped; bower-admin upgrade does) ([#131](https://github.com/obris-dev/openbower/issues/131)) ([712486b](https://github.com/obris-dev/openbower/commit/712486bfa9f5b40456773e505fb6e1c8429bf219))


### Chores

* remove the List to Sheet codemod ([#132](https://github.com/obris-dev/openbower/issues/132)) ([5bcec99](https://github.com/obris-dev/openbower/commit/5bcec99054ad43104f68f3f225f2aec3a300cef8))

## [0.0.8](https://github.com/obris-dev/openbower/compare/v0.0.7...v0.0.8) (2026-11-09)


### Features

* **core:** a signals client, the app's way to the hosted signals service ([#128](https://github.com/obris-dev/openbower/issues/128)) ([5f6e842](https://github.com/obris-dev/openbower/commit/5f6e8421c4e685675a11d0526ae626edbf9933df))
* **web:** paint stored column widths before first paint ([#122](https://github.com/obris-dev/openbower/issues/122)) ([609cd19](https://github.com/obris-dev/openbower/commit/609cd19c18989d678f0488ebe9ffb58a5efaf772))


### Bug fixes

* **deps:** lift brotli, undici, body-parser, zod and setuptools past their advisories ([#129](https://github.com/obris-dev/openbower/issues/129)) ([fe10ba5](https://github.com/obris-dev/openbower/commit/fe10ba56f4c0ce985f2c75496cf81d9aa97449e8))
* **deps:** lift certifi and glob past their advisories ([#120](https://github.com/obris-dev/openbower/issues/120)) ([93ce513](https://github.com/obris-dev/openbower/commit/93ce513a1715c6b8900ab0751d9b2a39a72350a6))
* **deps:** lift next, djangorestframework and opentelemetry-api past their advisories ([#123](https://github.com/obris-dev/openbower/issues/123)) ([0f897a5](https://github.com/obris-dev/openbower/commit/0f897a5c68316697ca60e636738ec49b8b062dd5))
* **deps:** lift the OpenNext adapter to one that knows next 16.4 ([#124](https://github.com/obris-dev/openbower/issues/124)) ([baaa067](https://github.com/obris-dev/openbower/commit/baaa067599a68eef6b26859ded80b621b99e444c))
* **web:** a column being named has its cells down the sheet ([#126](https://github.com/obris-dev/openbower/issues/126)) ([12ffc96](https://github.com/obris-dev/openbower/commit/12ffc961eb5c977127c97ceb9f70bf8fab38f4f9))
* **web:** paint the whole sheet on surface, one rule under the toolbar ([#118](https://github.com/obris-dev/openbower/issues/118)) ([8531de1](https://github.com/obris-dev/openbower/commit/8531de13e1998a9d436c6062f5845cb8aead77bf))
* **web:** the header's bottom rule ends at the last column ([#121](https://github.com/obris-dev/openbower/issues/121)) ([bf3eada](https://github.com/obris-dev/openbower/commit/bf3eada5a6c1ef794b4b1ad00c1e1c210274c6bc))

## [0.0.7](https://github.com/obris-dev/openbower/compare/v0.0.6...v0.0.7) (2026-10-22)


### Features

* row selection, typing into cells, and an add-rows line on the sheet, with the rows delete and the receipts behind them ([#114](https://github.com/obris-dev/openbower/issues/114)) ([8900966](https://github.com/obris-dev/openbower/commit/8900966253b3468c3296ed8b564f3717850be5d9))

## [0.0.6](https://github.com/obris-dev/openbower/compare/v0.0.5...v0.0.6) (2026-10-21)


### Features

* a right-click menu on the sheet's cells with Copy, Paste and Delete row, the grid's first writes ([#113](https://github.com/obris-dev/openbower/issues/113)) ([1c5d36a](https://github.com/obris-dev/openbower/commit/1c5d36ad4f84144cecd2e797f4afa7181d28a761))
* **web:** the sheet as a fixed-width grid: resizable 200px columns, virtual rows, everything left aligned ([#112](https://github.com/obris-dev/openbower/issues/112)) ([eb86fc7](https://github.com/obris-dev/openbower/commit/eb86fc790d841ec3cccd24889b2e1abbbd7f36a2))


### Bug fixes

* **web:** a sheet with no rows can still get its first column ([#110](https://github.com/obris-dev/openbower/issues/110)) ([6efa118](https://github.com/obris-dev/openbower/commit/6efa1185280e2e549bdddf4b427563653eeaee65))

## [0.0.5](https://github.com/obris-dev/openbower/compare/v0.0.4...v0.0.5) (2026-10-20)


### Features

* API keys in settings and a Push rows panel on every sheet ([#108](https://github.com/obris-dev/openbower/issues/108)) ([18fa6e9](https://github.com/obris-dev/openbower/commit/18fa6e918955169062b744f85878140d4ccd0ee0))

## [0.0.4](https://github.com/obris-dev/openbower/compare/v0.0.3...v0.0.4) (2026-10-20)


### Features

* sign in with Google and GitHub from the hosted card ([#102](https://github.com/obris-dev/openbower/issues/102)) ([a3aabcf](https://github.com/obris-dev/openbower/commit/a3aabcfa970ccaafb9ace9bb4dd50acca165241e))
* sign out from the hosted-access gate ([#106](https://github.com/obris-dev/openbower/issues/106)) ([e117ebe](https://github.com/obris-dev/openbower/commit/e117ebe169736e159f7069d81414daabf566ee92))
* test a webhook destination from the add form, before it is saved ([#107](https://github.com/obris-dev/openbower/issues/107)) ([ce99716](https://github.com/obris-dev/openbower/commit/ce9971671a06a41c0619b4f0cd5a32a74b8053ed))

## [0.0.3](https://github.com/obris-dev/openbower/compare/v0.0.2...v0.0.3) (2026-10-15)


### Features

* published core and web images, built and started on every PR ([#96](https://github.com/obris-dev/openbower/issues/96)) ([a532679](https://github.com/obris-dev/openbower/commit/a5326799df333cab8dacecde792cf63280bfd2f1))
* sign-in returns to the page it started from ([#94](https://github.com/obris-dev/openbower/issues/94)) ([9627e82](https://github.com/obris-dev/openbower/commit/9627e8257f5977dc28fb279cc00cc945dfb2dcd5))
* the hosted deployment refuses an account without the grant ([#92](https://github.com/obris-dev/openbower/issues/92)) ([874d3c5](https://github.com/obris-dev/openbower/commit/874d3c5f0f6b0f41bdcf3ef3e8ac05209b4a3303))
* the on-the-list page's install line copies with one click ([#100](https://github.com/obris-dev/openbower/issues/100)) ([308ae93](https://github.com/obris-dev/openbower/commit/308ae9315ec0be34a490b95220011f3aa664c5b1))
* the product app builds for Cloudflare Workers ([#98](https://github.com/obris-dev/openbower/issues/98)) ([d907228](https://github.com/obris-dev/openbower/commit/d90722855e2c7993f152d9992e1d1cef4d221a3e))


### Bug fixes

* an install signs in at the one login page, never on its own ([#93](https://github.com/obris-dev/openbower/issues/93)) ([63d482a](https://github.com/obris-dev/openbower/commit/63d482a1076b047be9de035d9a31ed03f2d0a04e))
* the deployment include takes this app's leaf, not a moved path ([#99](https://github.com/obris-dev/openbower/issues/99)) ([335d22a](https://github.com/obris-dev/openbower/commit/335d22af8ad53f7c9e58af9b135418da8f0ab742))
* the hosted login card says it is signing in a self-hosted install in its one line, not a third ([#101](https://github.com/obris-dev/openbower/issues/101)) ([5d2f14e](https://github.com/obris-dev/openbower/commit/5d2f14edb1202df11fcb199b354b6c3f67091263))
* the published builds carry no provenance manifest, the unknown/unknown entry on the package page ([#97](https://github.com/obris-dev/openbower/issues/97)) ([fad4206](https://github.com/obris-dev/openbower/commit/fad4206cdc23a287a63528ce5164b98b4652c688))
* version says whether the install is up to date ([#90](https://github.com/obris-dev/openbower/issues/90)) ([f8f327d](https://github.com/obris-dev/openbower/commit/f8f327df6038d7e7274b89f141d5c5e34d456eb6))

## [0.0.2](https://github.com/obris-dev/openbower/compare/v0.0.1...v0.0.2) (2026-10-15)


### Features

* one-command install and the bower-admin operator command ([#87](https://github.com/obris-dev/openbower/issues/87)) ([cbea14d](https://github.com/obris-dev/openbower/commit/cbea14dfbed72e801abb4f0485f49efd38ea88a6))
* the site serves the installer to curl at the root URL ([#89](https://github.com/obris-dev/openbower/issues/89)) ([afcd464](https://github.com/obris-dev/openbower/commit/afcd46449e85da745fa91e1850b737888e803b46))
* **web:** the marketing site deploys to Cloudflare Workers ([#76](https://github.com/obris-dev/openbower/issues/76)) ([7cc5747](https://github.com/obris-dev/openbower/commit/7cc57475c06a0953dfabb983acb6fe25f5d56143))


### Bug fixes

* a fresh clone's make up builds the core image instead of pulling it ([#83](https://github.com/obris-dev/openbower/issues/83)) ([7fbc4a2](https://github.com/obris-dev/openbower/commit/7fbc4a2f4eaf2af9ce5558f821c49dfaea003c5c))
* a fresh clone's make up no longer warns about pulling the core image ([#84](https://github.com/obris-dev/openbower/issues/84)) ([14c39a6](https://github.com/obris-dev/openbower/commit/14c39a60119422538310a5ae4e121c522e3fa8ab))
* **deps:** the open dependency alerts ([#82](https://github.com/obris-dev/openbower/issues/82)) ([66fbe97](https://github.com/obris-dev/openbower/commit/66fbe97e9995af6c3deb873db4e75286db33a0b4))
* make up waits until the web dev servers answer ([#85](https://github.com/obris-dev/openbower/issues/85)) ([a40b553](https://github.com/obris-dev/openbower/commit/a40b5535eae8ce3b90513aed2fa9d113b448eda4))
* the setup walkthroughs show only on a self-hosted deployment ([#88](https://github.com/obris-dev/openbower/issues/88)) ([74a7969](https://github.com/obris-dev/openbower/commit/74a796914fbf1408eaef38a147dbcb15c34be5cb))

## 0.0.1 (2026-10-06)


### Features

* a door's trouble is transport and data, never a bad agent ([#15](https://github.com/obris-dev/openbower/issues/15)) ([7effbe4](https://github.com/obris-dev/openbower/commit/7effbe444e3861e9c429b476ce8ee51a392f7cf3))
* a local install signs in against the hosted hub ([#72](https://github.com/obris-dev/openbower/issues/72)) ([69f1644](https://github.com/obris-dev/openbower/commit/69f164472d21310e0bbaadca6dde768d205dd5eb))
* a row's work is one kind-blind loop ([#47](https://github.com/obris-dev/openbower/issues/47)) ([0195690](https://github.com/obris-dev/openbower/commit/0195690a985ccdcb4595eb5d2ab5f6ca0acf269c))
* agents (roster, builder, test bench, spec-door providers) ([#5](https://github.com/obris-dev/openbower/issues/5)) ([176590a](https://github.com/obris-dev/openbower/commit/176590a851b09a69056773bc701681ac9b90aac4))
* AI columns (durable fills, diagnosed cells, spend consent) ([#6](https://github.com/obris-dev/openbower/issues/6)) ([cf54d49](https://github.com/obris-dev/openbower/commit/cf54d4925374ee7b2512c9339c85769e47fb82b2))
* async row-push webhook (POST /v1/lists/{id}/ingest) ([#29](https://github.com/obris-dev/openbower/issues/29)) ([eaf229f](https://github.com/obris-dev/openbower/commit/eaf229f5ba4f3caded0d8973437944f44a2d86eb))
* auth end to end in the browser ([#2](https://github.com/obris-dev/openbower/issues/2)) ([8989d87](https://github.com/obris-dev/openbower/commit/8989d8799b78f3ec1cc7d663f589973732b45811))
* column reorder (header drag, per-column menu) ([#7](https://github.com/obris-dev/openbower/issues/7)) ([4c4fa0b](https://github.com/obris-dev/openbower/commit/4c4fa0b4e4e1806e18132884e9448679c3447c18))
* core verifies machine tokens by relaying to the hub (no secret) ([#27](https://github.com/obris-dev/openbower/issues/27)) ([d19bfe6](https://github.com/obris-dev/openbower/commit/d19bfe6647c7a86ab944ba4a5345d0c54ccd1ef3))
* discover end to end (proxy, contract, web surface) ([#3](https://github.com/obris-dev/openbower/issues/3)) ([ebfa376](https://github.com/obris-dev/openbower/commit/ebfa37694412a24c138ad778f15632d92c0d3fd4))
* ingest push overrides AI columns + type-validates at the POST ([#36](https://github.com/obris-dev/openbower/issues/36)) ([270391f](https://github.com/obris-dev/openbower/commit/270391f891f92a7f47a037102ce4192540fb25c7))
* Kafka ingest bus + deduping worker (apply is a log for now) ([#30](https://github.com/obris-dev/openbower/issues/30)) ([ffa60e0](https://github.com/obris-dev/openbower/commit/ffa60e0f33bbab8e421aeea5fa1f6f8b4d4b8b75))
* serper replaces dataforseo as the metered search door ([#23](https://github.com/obris-dev/openbower/issues/23)) ([f6f25f7](https://github.com/obris-dev/openbower/commit/f6f25f7aa5696c1afe7656de07c4fe853b9b4d29))
* the ingest worker appends pushed rows to the sheet ([#31](https://github.com/obris-dev/openbower/issues/31)) ([71111db](https://github.com/obris-dev/openbower/commit/71111db7aa2079a49827961cfb7265d0d7fd8a82))
* the marketing site as its own web app (@bower/marketing, :3005) ([#12](https://github.com/obris-dev/openbower/issues/12)) ([2e950b3](https://github.com/obris-dev/openbower/commit/2e950b31f3057a6fdb029ee8bdc6804594575aa8))
* the Send webhook column persists ([#41](https://github.com/obris-dev/openbower/issues/41)) ([aae66df](https://github.com/obris-dev/openbower/commit/aae66df2ef1f6a8e9213d9f416db7b1ec1c2a756))
* the Send webhook column tab, whose one action is Test ([#40](https://github.com/obris-dev/openbower/issues/40)) ([ddc94dd](https://github.com/obris-dev/openbower/commit/ddc94dd2660995b4e0a1a43d0abbc78373a3ba2b))
* the workflow substrate (Workflow / NodePath / Node, agent_id -&gt; node_id) ([#38](https://github.com/obris-dev/openbower/issues/38)) ([db6fe4f](https://github.com/obris-dev/openbower/commit/db6fe4f979990c653093c50fb478626dcb6e147e))
* unify fill + autofill on one task state machine (provision/process split) ([#35](https://github.com/obris-dev/openbower/issues/35)) ([a5afe9c](https://github.com/obris-dev/openbower/commit/a5afe9c38b6797e045e438ceccece92ac7e51110))
* webhook destinations and the settings area ([#39](https://github.com/obris-dev/openbower/issues/39)) ([d6c905b](https://github.com/obris-dev/openbower/commit/d6c905b2e472b305910c0dca67f207b61c02cb69))


### Bug fixes

* drop the account-reassurance line from the sign-in-failed card ([#14](https://github.com/obris-dev/openbower/issues/14)) ([760cbdf](https://github.com/obris-dev/openbower/commit/760cbdf49be7a11f89e1a2baed28ffaf9016392a))
* drop the spend footer from the AI column drawer ([#8](https://github.com/obris-dev/openbower/issues/8)) ([5812938](https://github.com/obris-dev/openbower/commit/5812938de260727878a26e4d86c3460faa044de2))
* hold the List lock over the columns write, not the queue insert ([#10](https://github.com/obris-dev/openbower/issues/10)) ([69a1889](https://github.com/obris-dev/openbower/commit/69a18894834368a64a9178ca006f7ea4cd670e63))
* machine-auth review follow-ups (core) ([#28](https://github.com/obris-dev/openbower/issues/28)) ([dd2720f](https://github.com/obris-dev/openbower/commit/dd2720f4dcb581a7545385ef6ab62aef42e53389))
* the consent echo refuses growth only ([#11](https://github.com/obris-dev/openbower/issues/11)) ([b8da449](https://github.com/obris-dev/openbower/commit/b8da44906f461e71f252585a93e6df1694b73ce2))
