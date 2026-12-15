<h1 align="center">Chameleon</h1>

<p align="center"><b>A reprogrammable protocol emulator ASIC</b></p>

<p align="center">
Chameleon is a chip that can be reprogrammed after fabrication to speak digital protocols, from UART, SPI and I2C up to low-speed USB.
Four cycle-exact engines share a pool of protocol-neutral helpers (CRC, bit stuffing, line coding, clock recovery) and a 24-pin crossbar, so new protocols are firmware, not silicon.
It is designed in Hardcaml and checked against an independently written Python model, third-party sigrok decoders and formal proofs.
</p>

<!--- Design, silicon and verification --->
<p align="center"><sub><b>Design, silicon & verification:</b></sub></p>
<p align="center">
  <img src="https://img.shields.io/badge/Hardcaml-1F2937?style=for-the-badge">
  <img src="https://img.shields.io/badge/OCaml-%23EC6813.svg?style=for-the-badge&logo=ocaml&logoColor=white">
  <img src="https://img.shields.io/badge/Verilog-5C2D91?style=for-the-badge">
  <img src="https://img.shields.io/badge/python-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54">
  <img src="https://img.shields.io/badge/Tiny%20Tapeout-IHP%20130nm-0B7285?style=for-the-badge">
  <img src="https://img.shields.io/badge/LibreLane-OpenROAD-2B8A3E?style=for-the-badge">
  <img src="https://img.shields.io/badge/cocotb-Verilator-C92A2A?style=for-the-badge">
  <img src="https://img.shields.io/badge/SymbiYosys-5F3DC4?style=for-the-badge">
  <img src="https://img.shields.io/badge/sigrok-E67700?style=for-the-badge">
</p>

<!--- Tooling --->
<p align="center"><sub><b>Tooling:</b></sub></p>
<p align="center">
  <img src="https://img.shields.io/badge/Claude%20Code-D97757?style=for-the-badge&logo=claude&logoColor=white">
  <img src="https://img.shields.io/badge/GitHub%20Actions-%232671E5.svg?style=for-the-badge&logo=githubactions&logoColor=white">
  <img src="https://img.shields.io/badge/docker-%230db7ed.svg?style=for-the-badge&logo=docker&logoColor=white">
  <img src="https://img.shields.io/badge/WSL2-Ubuntu-E95420?style=for-the-badge&logo=ubuntu&logoColor=white">
</p>

- **Competition:** [Jane Street Protocol Emulator ASIC Competition](https://blog.janestreet.com/protocol-emulator-asic-competition/)
- **Competitor:** Vignesh Nagarajan ([vignesh-nagarajan-vn](https://github.com/vignesh-nagarajan-vn)), solo entry
- **Target:** Tiny Tapeout IHP SG13CMOS5L shuttle, 8x4 tiles, 60 MHz, top module `tt_um_vignesh_nagarajan_vn_chameleon`
- **Prize:** about four entries are fabricated on the March 2027 shuttle
- **Schedule:** build sprint Dec 15 to 20, 2026; done by Dec 24; competition deadline Jan 18, 2027
- **Status:** day 1 in progress: toolchain, Tiny Tapeout template, ISA and architecture drafts ([docs/isa.md](docs/isa.md), [docs/architecture.md](docs/architecture.md)), gate G1 Hardcaml build
- **Plan:** [docs/PLAN.md](docs/PLAN.md) covers architecture, ISA, verification, schedule and decisions
