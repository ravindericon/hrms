import 'package:flutter_test/flutter_test.dart';
import 'package:hrms_app/features/social/data/social_models.dart';

void main() {
  test('feed post parses reactions and supports optimistic copy', () {
    final p = FeedPost.fromJson({
      'id': 'p1',
      'kind': 'birthday',
      'title': 'Happy Birthday, Neha Gupta!',
      'body': '',
      'created_at': '2026-11-27T01:30:00+00:00',
      'pinned': false,
      'reactions': {'celebrate': 2, 'love': 1},
      'comment_count': 3,
      'staff': {'id': 's1', 'name': 'Neha Gupta', 'designation': 'Accountant', 'department': 'Finance'},
      'meta': {},
    });
    expect(p.reactionTotal, 3);
    expect(p.staff!.initials, 'NG');
    expect(p.staff!.subtitle, 'Accountant · Finance');
    final q = p.copyWith(reactions: {'like': 1}, myReaction: 'like');
    expect(q.myReaction, 'like');
    expect(q.copyWith(clearMine: true).myReaction, isNull);
  });

  test('profile parses manager and team', () {
    final pr = Profile.fromJson({
      'id': 's2',
      'name': 'Rahul Verma',
      'designation': 'Operations Manager',
      'birthday': '7 November',
      'years_with_us': 3,
      'manager': {'id': 's1', 'name': 'Priya Sharma'},
      'team': [
        {'id': 's3', 'name': 'Amit Kumar'},
      ],
      'today': 'in_office',
    });
    expect(pr.manager!.name, 'Priya Sharma');
    expect(pr.team.single.initials, 'AK');
    expect(pr.today, 'in_office');
  });
}
