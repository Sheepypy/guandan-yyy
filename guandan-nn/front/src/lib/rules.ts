/** 前端只做牌型名称展示，合法性一律由后端掼蛋规则引擎判定。 */

const TYPE_NAMES: Record<string, string> = {
  PASS: '过',
  Single: '单张',
  Pair: '对子',
  Trips: '三张',
  ThreeWithTwo: '三带二',
  TwoTrips: '钢板',
  ThreePair: '三连对',
  Straight: '顺子',
  StraightFlush: '同花顺',
  Bomb: '炸弹',
  FourKings: '王炸',
  tribute: '进贡',
  back: '还贡',
};

export function handTypeLabel(type: string): string {
  return TYPE_NAMES[type] ?? type;
}

export function isBombType(type: string): boolean {
  return type === 'Bomb' || type === 'StraightFlush' || type === 'FourKings';
}
