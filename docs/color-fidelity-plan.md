# ansishot - plan couleur : reconnaissance + fidélité au terminal visé

Deux objectifs distincts :
1. **Reconnaissance** : parser correctement tout ce que le terminal émet (attributs
   SGR complets, formes colon, backgrounds, séquences non-SGR à ignorer).
2. **Fidélité** : reproduire les *vraies* couleurs telles que l'operateur les a vues,
   ce qui dépend de la palette du terminal visé (les 16 couleurs ANSI ne sont pas
   standard : le rouge de GNOME Terminal n'est pas celui de Windows Terminal).

Principe directeur inchangé : mono-fichier, Pillow only, defaults qui marchent sans
config. Chaque ajout est un attribut de style ou une palette de donnees, pas une refonte.

## 1. Etat actuel et manques

Supporte aujourd'hui : SGR `\x1b[...m` en `;`, 16 couleurs (30-37/90-97), 256
(`38;5;n`), truecolor (`38;2;r;g;b`), reset/bold, bg (`48;...`) consomme mais ignore.
Palette 16 couleurs figee (style VS Code). Foreground seul. Themes dark/light.

Manques qui cassent la fidelite :
- **Backgrounds non rendus** (surlignage `ls`, matches `grep`, selections, `vim`).
- **Attributs manquants** : inverse (7), underline (4), dim (2), italic (3),
  strike (9), conceal (8). Inverse et underline sont tres courants (man, vim, ls).
- **Bold = seulement plus clair**, pas de vraie graisse de police.
- **Forme colon ignoree** : `38:5:n` et `38:2::r:g:b` (emis par libvte/tmux) ne
  matchent pas le parser actuel -> couleurs perdues.
- **Autres escapes non filtres** : OSC (titre fenetre `\x1b]0;...\x07`), CSI non-SGR
  (deplacements curseur) apparaissent comme du texte parasite.
- **Palette non configurable** : impossible de coller la palette du terminal vise.
- **Default fg/bg** codes en dur, non lies au theme du terminal.

## 2. Workstream A - Durcir la reconnaissance (fondation) [FAIT]

Faible risque, gros gain de fidelite. A faire en premier.

1. **Filtrer les escapes non-SGR** avant parsing, pour ne pas les rendre en texte :
   - OSC : `\x1b\][^\x07\x1b]*(\x07|\x1b\\)`
   - CSI non-SGR : `\x1b\[[0-9;?]*[@-~]` quand la lettre finale n'est pas `m`
   - Escapes simples : `\x1b[@-Z\\-_]`
   Ne garder que les SGR pour la coloration ; tout le reste est supprime.
2. **Supporter la forme colon** : un token SGR peut contenir des `:`
   (`38:5:196`, `38:2::200:100:50`, `4:3` underline ondule). Tokeniser sur `;`
   puis, si le token contient `:`, le re-splitter sur `:` et interpreter pareil que
   la forme `;`. Gerer le champ colorspace vide de `38:2::r:g:b`.
3. **Params vides et `\x1b[m`** : traiter comme reset (deja partiellement fait).

Tests : parser `38:5:n`, `38:2::r:g:b`, une ligne avec OSC + SGR, un CSI curseur
au milieu du texte -> le texte reste, l'escape disparait.

## 3. Workstream B - Attributs SGR complets + rendu [FAIT]

Le modele de segment passe de `(text, color)` a `(text, style)` ou `style` porte :
`fg, bg, bold, dim, italic, underline, reverse, conceal, strike`. Namedtuple avec
`fg` en premier pour limiter la casse de l'API lib (bump mineur + CHANGELOG, pre-1.0).

Codes a gerer dans `_apply_sgr` : 2 dim, 3 italic, 4 underline, 7 reverse, 8 conceal,
9 strike, 22 (ni bold ni dim), 23, 24, 27, 29 (resets correspondants), 40-47/100-107
et `48;5`/`48;2` pour le bg.

Rendu (`_draw`) par segment :
- **bg** : `d.rectangle` rempli derriere le texte (x, y, x+char_w*len, y+lh).
- **reverse** : echanger fg/bg au moment du rendu (defaut bg = bg du theme).
- **conceal** : fg = bg.
- **dim** : fg mixe vers le bg a ~40 %.
- **bold / italic** : charger 4 variantes de police (regular, bold, italic,
  bold-italic ; DejaVu Sans Mono et Consolas les ont) ; fallback regular si absente.
- **underline / strike** : `d.line` a la bonne hauteur.
- Option `--bold-mode bright|weight|both` : legacy (eclaircit), vraie graisse, ou
  les deux. Defaut `weight`.

Tests : reverse echange bien fg/bg ; segment bg produit un rectangle non-fond ;
dim assombrit ; underline dessine une ligne (pixel test a la hauteur attendue).

## 4. Workstream C - Palette du terminal vise (coeur de la fidelite)

Les 16 index ANSI + default fg/bg dependent du terminal. On rend ca **donnee**.

[C.1-C.2 FAIT : presets integres + default fg/bg via --terminal]

1. **Presets integres** : `PALETTES = {name: {0..15: (r,g,b), "fg":..., "bg":...}}`.
   Fournir au minimum : `vscode` (actuel), `xterm`, `tango` (GNOME), `campbell`
   (Windows Terminal), `solarized-dark`, `solarized-light`, `dracula`, `onedark`.
   `--terminal NAME` selectionne. Le theme fixe aussi default fg/bg (fin du hardcode).
2. **Mapping index->palette** : index 0-7 -> couleurs normales, 8-15 -> bright ;
   les 16 premieres entrees du 256 pointent sur cette palette (donc `38;5;1` suit
   la palette choisie). Le cube 6x6x6 et la rampe gris restent standard xterm.
[C.3 FAIT : import via --palette pour WT/iTerm/Kitty/Xresources ; Alacritty non couvert]

3. **Importer une vraie config** via `--palette FILE`, autodetection par extension /
   contenu :
   - **Windows Terminal** (JSON scheme) : cles `black..brightWhite`, `foreground`,
     `background`.
   - **iTerm2** `.itermcolors` (plist XML) : `Ansi 0..15 Color` avec
     `Red/Green/Blue Component` en float 0..1.
   - **Xresources** : lignes `*color0: #rrggbb`, `*foreground:`, `*background:`.
   - **Alacritty** (yaml) / **Kitty** (conf) : `color0 #rrggbb`, `foreground ...`.
   Un petit parseur par format (~15 lignes chacun), tous produisent le meme dict.

Tests : importer un scheme WT d'exemple et un `.itermcolors` -> dict 16+fg+bg correct ;
`--terminal dracula` change bien le rendu d'une couleur connue.

## 5. Workstream D - Capture truecolor d'abord (fidelite sans deviner) [FAIT]

La palette ne sert que pour les captures **indexees** (16/256). Si on capture en
**truecolor**, chaque couleur est un RGB explicite : la reproduction est exacte,
independamment du terminal. A documenter comme voie royale :

```bash
COLORTERM=truecolor script -qc 'ip -c a; ss -tunlp' recon.txt
```

Beaucoup d'outils (ls, bat, delta, exa) emettent alors du `38;2;r;g;b`. Message
d'aide : si la sortie est indexee et qu'aucun `--terminal` n'est donne, suggerer soit
`--terminal <nom>`, soit une capture truecolor pour une fidelite parfaite.

## 6. CLI / MCP [FAIT]

Nouveaux flags : `--terminal NAME`, `--palette FILE`, `--bold-mode`. Le tool MCP
`render_terminal` gagne `terminal` et `palette` (chemin ou nom). Defaults inchanges
-> l'usage simple ne bouge pas.

## 7. Ordre de livraison

1. Workstream A (parser robuste : non-SGR + colon). Fondation, gros gain immediat.
2. Workstream B (attributs + bg + polices bold/italic). Le rendu devient "vrai".
3. Workstream C.1-C.2 (presets + default fg/bg lies au theme).
4. Workstream C.3 (importateurs de configs reelles).
5. Workstream D (doc truecolor + messages d'aide).
6. Tests de fidelite au pixel + exemples montrant plusieurs terminaux.

Chaque etape est livrable seule et n'empeche pas les autres.

## 8. Hors scope (YAGNI)

Sixel / images inline, clignotement (blink), ligatures, anti-aliasing subpixel,
rendu du curseur, hyperliens OSC 8 cliquables. A ajouter seulement si demande.
