export const WIDE_ROUTE_SIDE = 2;
export type BoardSide = 0 | 1 | typeof WIDE_ROUTE_SIDE;

export function decodeBoardSide(value: unknown): BoardSide {
  if (value === 'WideRoute') return WIDE_ROUTE_SIDE;
  return value === 'SideB' ? 1 : 0;
}
