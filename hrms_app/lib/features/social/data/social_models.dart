// Company feed (`/feed`) and people directory (`/directory`).

class PersonCard {
  const PersonCard({required this.id, required this.name, this.designation, this.department, this.branch, this.code});

  factory PersonCard.fromJson(Map<String, dynamic> j) => PersonCard(
    id: (j['id'] as String?) ?? '',
    name: j['name'] as String,
    designation: j['designation'] as String?,
    department: j['department'] as String?,
    branch: j['branch'] as String?,
    code: j['employee_code'] as String?,
  );

  final String id;
  final String name;
  final String? designation;
  final String? department;
  final String? branch;
  final String? code;

  String get initials {
    final p = name.trim().split(RegExp(r'\s+')).where((x) => x.isNotEmpty).toList();
    if (p.isEmpty) return '?';
    return (p.first[0] + (p.length > 1 ? p.last[0] : '')).toUpperCase();
  }

  String get subtitle => [designation, department].whereType<String>().join(' · ');
}

class FeedPost {
  const FeedPost({
    required this.id,
    required this.kind,
    required this.title,
    required this.body,
    required this.createdAt,
    required this.pinned,
    required this.reactions,
    required this.commentCount,
    this.staff,
    this.author,
    this.myReaction,
    this.years,
  });

  factory FeedPost.fromJson(Map<String, dynamic> j) => FeedPost(
    id: j['id'] as String,
    kind: j['kind'] as String,
    title: j['title'] as String,
    body: (j['body'] as String?) ?? '',
    createdAt: DateTime.parse(j['created_at'] as String).toLocal(),
    pinned: (j['pinned'] as bool?) ?? false,
    reactions: {
      for (final e in ((j['reactions'] as Map?) ?? const {}).entries) e.key as String: (e.value as num).toInt(),
    },
    commentCount: (j['comment_count'] as num? ?? 0).toInt(),
    staff: j['staff'] == null ? null : PersonCard.fromJson(j['staff'] as Map<String, dynamic>),
    author: j['author'] as String?,
    myReaction: j['my_reaction'] as String?,
    years: ((j['meta'] as Map?)?['years'] as num?)?.toInt(),
  );

  final String id;

  /// birthday | anniversary | new_joiner | holiday | announcement
  final String kind;
  final String title;
  final String body;
  final DateTime createdAt;
  final bool pinned;
  final Map<String, int> reactions;
  final int commentCount;
  final PersonCard? staff;
  final String? author;
  final String? myReaction;
  final int? years;

  int get reactionTotal => reactions.values.fold(0, (a, b) => a + b);

  FeedPost copyWith({Map<String, int>? reactions, String? myReaction, bool clearMine = false, int? commentCount}) =>
      FeedPost(
        id: id,
        kind: kind,
        title: title,
        body: body,
        createdAt: createdAt,
        pinned: pinned,
        reactions: reactions ?? this.reactions,
        commentCount: commentCount ?? this.commentCount,
        staff: staff,
        author: author,
        myReaction: clearMine ? null : (myReaction ?? this.myReaction),
        years: years,
      );
}

class UpcomingEvent {
  const UpcomingEvent({required this.kind, required this.inDays, required this.person, this.years});

  factory UpcomingEvent.fromJson(Map<String, dynamic> j) => UpcomingEvent(
    kind: j['kind'] as String,
    inDays: (j['in_days'] as num).toInt(),
    person: PersonCard.fromJson(j['staff'] as Map<String, dynamic>),
    years: (j['years'] as num?)?.toInt(),
  );

  final String kind;
  final int inDays;
  final PersonCard person;
  final int? years;
}

class FeedComment {
  const FeedComment({
    required this.id,
    required this.name,
    required this.text,
    required this.createdAt,
    required this.mine,
    this.designation,
  });

  factory FeedComment.fromJson(Map<String, dynamic> j) => FeedComment(
    id: j['id'] as String,
    name: j['name'] as String,
    text: j['text'] as String,
    createdAt: DateTime.parse(j['created_at'] as String).toLocal(),
    mine: (j['mine'] as bool?) ?? false,
    designation: j['designation'] as String?,
  );

  final String id;
  final String name;
  final String text;
  final DateTime createdAt;
  final bool mine;
  final String? designation;
}

class Profile {
  const Profile({
    required this.card,
    required this.team,
    this.email,
    this.phone,
    this.birthday,
    this.joiningDate,
    this.yearsWithUs,
    this.manager,
    this.today,
    this.isMe = false,
  });

  factory Profile.fromJson(Map<String, dynamic> j) => Profile(
    card: PersonCard.fromJson(j),
    team: [for (final t in (j['team'] as List? ?? const [])) PersonCard.fromJson(t as Map<String, dynamic>)],
    email: j['email'] as String?,
    phone: j['phone'] as String?,
    birthday: j['birthday'] as String?,
    joiningDate: j['joining_date'] == null ? null : DateTime.parse(j['joining_date'] as String),
    yearsWithUs: (j['years_with_us'] as num?)?.toInt(),
    manager: j['manager'] == null ? null : PersonCard.fromJson(j['manager'] as Map<String, dynamic>),
    today: j['today'] as String?,
    isMe: (j['is_me'] as bool?) ?? false,
  );

  final PersonCard card;
  final List<PersonCard> team;
  final String? email;
  final String? phone;
  final String? birthday;
  final DateTime? joiningDate;
  final int? yearsWithUs;
  final PersonCard? manager;

  /// in_office | left_for_day | on_leave | null
  final String? today;
  final bool isMe;
}

/// "2h", "3d", "12 Nov"
String timeAgo(DateTime t) {
  final d = DateTime.now().difference(t);
  if (d.inMinutes < 1) return 'now';
  if (d.inMinutes < 60) return '${d.inMinutes}m';
  if (d.inHours < 24) return '${d.inHours}h';
  if (d.inDays < 7) return '${d.inDays}d';
  const m = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  return '${t.day} ${m[t.month - 1]}';
}
