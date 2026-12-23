// Pixel geometry of the personal boards. Flat-top hexes in columns; odd columns sit half a
// hex lower, exactly like the printed board (and like crates/harmonies-engine/src/geometry.rs).
// Buildout's wide board is the same grid turned a quarter clockwise, so it stands upright:
// rows of pointy-top hexes instead of columns.

import { WIDE_ROUTE_SIDE, type BoardSide } from '../skins/edition.js';

export const SQRT3 = Math.sqrt(3);

/** Spaces per column. Side A: 5-4-5-4-5 (23 spaces). Side B: 4-3-4-3-4-3-4 (25 spaces). */
const COLUMNS: number[][] = [
  [5, 4, 5, 4, 5],
  [4, 3, 4, 3, 4, 3, 4]
];

export interface HexCell {
  index: number;
  col: number;
  row: number;
  /** Centre, in units of the hex radius. */
  x: number;
  y: number;
}

export interface BoardLayout {
  cells: HexCell[];
  /** Bounding box of all hexes, in units of the hex radius. */
  width: number;
  height: number;
  /** Pointy-top hexes (the grid is turned a quarter). */
  pointy: boolean;
}

const [sideA, sideB]: BoardLayout[] = COLUMNS.map((columns) => {
  const cells: HexCell[] = [];
  columns.forEach((count, col) => {
    for (let row = 0; row < count; row++) {
      cells.push({
        index: cells.length,
        col,
        row,
        x: 1 + col * 1.5,
        y: SQRT3 / 2 + (row + (col % 2) * 0.5) * SQRT3
      });
    }
  });
  return {
    cells,
    width: 2 + (columns.length - 1) * 1.5,
    height: Math.max(...columns) * SQRT3,
    pointy: false
  };
});

/** A quarter turn clockwise, so (1, 0) points down. Never a mirror: habitats can't be flipped. */
const quarterTurn = (x: number, y: number) => ({ x: -y, y: x });

const wide: BoardLayout = {
  cells: sideB.cells.map((cell) => {
    const { x, y } = quarterTurn(cell.x, cell.y);
    return { ...cell, x: x + sideB.height, y };
  }),
  width: sideB.height,
  height: sideB.width,
  pointy: true
};

export function boardLayout(side: BoardSide): BoardLayout {
  return side === WIDE_ROUTE_SIDE ? wide : side === 1 ? sideB : sideA;
}

/** Pixel offset of an axial (q, r) step on the board's grid, in units of the radius. */
export function axialToXY(q: number, r: number, pointy = false): { x: number; y: number } {
  const x = 1.5 * q;
  const y = SQRT3 * (r + q / 2);
  return pointy ? quarterTurn(x, y) : { x, y };
}

/** SVG points of a flat-top (or pointy-top) hexagon. */
export function hexPoints(cx: number, cy: number, radius: number, pointy = false): string {
  const points: string[] = [];
  for (let i = 0; i < 6; i++) {
    const angle = (Math.PI / 3) * i + (pointy ? Math.PI / 6 : 0);
    points.push(
      `${(cx + radius * Math.cos(angle)).toFixed(2)},${(cy + radius * Math.sin(angle)).toFixed(2)}`
    );
  }
  return points.join(' ');
}

/** Are two spaces of the board adjacent? */
export function adjacent(side: BoardSide, a: number, b: number): boolean {
  const cells = boardLayout(side).cells;
  const dx = cells[a].x - cells[b].x;
  const dy = cells[a].y - cells[b].y;
  const distance = Math.hypot(dx, dy);
  return distance > 0.1 && distance < SQRT3 + 0.1;
}
