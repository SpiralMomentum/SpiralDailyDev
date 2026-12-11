import 'package:app_error/app_error.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:spiral_trade_show/features/info_shelf/presentation/info_shelf_cubit.dart';
import 'package:ui_components/card/detail_card.dart';
import 'package:ui_components/card/horizon_card.dart';
import 'package:ui_components/card/time_tab_card.dart';
import 'info_shelf_state.dart';
import 'package:intl/intl.dart';

class MainShelfPage extends StatelessWidget {
  final String horizonCardSectionTitle;
  final String detailCardSectionTitle;
  final String tabSectionTitle;
  final List<String> tabItemsTitle;
  final InfoShelfCubit infoShelfCubit;

  const MainShelfPage(
      {super.key,
      required this.horizonCardSectionTitle,
      required this.detailCardSectionTitle,
      required this.infoShelfCubit,
      required this.tabSectionTitle,
      required this.tabItemsTitle});

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => infoShelfCubit..initialLoadInfoList(),
      child: BlocBuilder<InfoShelfCubit, InfoShelfState>(
        builder: (context, state) {
          if (state.info.isNotEmpty) {
            return ListView.separated(
              itemBuilder: (BuildContext context, int index) {
                if (index == 0) {
                  return Semantics(
                    label: horizonCardSectionTitle,
                    child: HorizonCard(
                      sectionTitle: Text(horizonCardSectionTitle),
                      infoList: state.info,
                      sectionBackgroundColor: Colors.grey,
                      sectionHeight: MediaQuery.of(context).size.height * 0.5,
                      imageHeight: MediaQuery.of(context).size.height * 0.35,
                      imageWidth: MediaQuery.of(context).size.width * 0.6,
                    ),
                  );
                } else if (index == 1) {
                  return Semantics(
                    label: detailCardSectionTitle,
                    child: DetailCard(
                      sectionTitle: detailCardSectionTitle,
                      info: state.info.elementAt(3),
                      primaryColor: Colors.grey.shade500,
                    ),
                  );
                } else {
                  return Semantics(
                    label: tabSectionTitle,
                    child: TimeTabCard(
                      title: tabSectionTitle,
                      infoList: state.info,
                      backgroundColor: Colors.grey,
                      indicatorColor: Colors.pink,
                      tabs: [
                        ...tabItemsTitle.map((e) => Tab(
                              child: Text(e,
                                  style: const TextStyle(color: Colors.black)),
                            ))
                      ],
                      dateFormat: DateFormat("yyyy년 MM월 dd일"),
                    ),
                  );
                }
              },
              separatorBuilder: (_, __) => const SizedBox(height: 30),
              itemCount: 3,
            );
          }
          final failure = state.failure;
          if (state.status.isFailure && failure != null) {
            return ErrorView(
              failure: failure,
              onRetry: () => infoShelfCubit.initialLoadInfoList(),
            );
          }
          if (state.status.isSuccess) {
            return const EmptyView(
              icon: Icons.event_busy,
              message: '표시할 전시 정보가 없습니다.',
            );
          }
          return const Center(child: CircularProgressIndicator());
        },
      ),
    );
  }
}
