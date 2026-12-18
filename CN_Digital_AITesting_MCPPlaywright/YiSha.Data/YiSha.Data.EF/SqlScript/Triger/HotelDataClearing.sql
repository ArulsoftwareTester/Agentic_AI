USE [AITourismPlatform]
GO

/****** Object:  Trigger [dbo].[HotelDataClearing]    Script Date: 2025/4/29 10:46:50 ******/
SET ANSI_NULLS ON
GO

SET QUOTED_IDENTIFIER ON
GO




-- =============================================
-- Author:		<Author,,Name>
-- Create date: <Create Date,,>
-- Description:	<Description,,>
-- =============================================
CREATE OR ALTER   TRIGGER [dbo].[HotelDataClearing] 
   ON  [dbo].[HotelEntity]
   AFTER INSERT
AS 
BEGIN
	-- SET NOCOUNT ON added to prevent extra result sets from
	-- interfering with SELECT statements.
	SET NOCOUNT ON;
	DECLARE @Id bigint
	DECLARE @insertedMD5 nvarchar(max) 
	DECLARE @BaseModifyTime datetime2(7)
	DECLARE @PageUrl nvarchar(max)
	DECLARE @MMTExclusive nvarchar(max)
	DECLARE @Address nvarchar(max)
	DECLARE @Star float
	DECLARE @MainImage nvarchar(max)
	DECLARE @AmenitiesRating float
	DECLARE @UserRating float
	DECLARE @Warnning nvarchar(max)
	DECLARE @Description nvarchar(max)
	DECLARE @Amenities nvarchar(max)
	DECLARE @RoomAvailableMessage nvarchar(max)
	DECLARE @Lat nvarchar(20)
	DECLARE @Lng nvarchar(20)

	SELECT 
	@insertedMD5=NameMD5,
	@BaseModifyTime=BaseModifyTime,
	@PageUrl=PageUrl,
	@MMTExclusive=MMTExclusive,
	@Address=[Address],
	@Star=Star,
	@MainImage=MainImage,
	@AmenitiesRating=AmenitiesRating,
	@UserRating=UserRating,
	@Warnning=Warnning,
	@Description=[Description],
	@Amenities=Amenities,
	@RoomAvailableMessage=RoomAvailableMessage,
	@Id=Id,
	@Lat=Lat,
	@Lng=Lng
	From inserted
    -- Insert statements for trigger here
	BEGIN TRANSACTION
		IF  EXISTS (SELECT 1 FROM HotelClearedEntity Where NameMD5=@insertedMD5)
			BEGIN
				UPDATE HotelClearedEntity
				SET
				id=@id,
				BaseModifyTime=@BaseModifyTime,
				PageUrl=@PageUrl,
				MMTExclusive=@MMTExclusive,
				[Address]=@Address,
				Star=@Star,
				MainImage=@MainImage,
				AmenitiesRating=@AmenitiesRating,
				UserRating=@UserRating,
				Warnning=@Warnning,
				[Description]=@Description,
				Amenities=@Amenities,
				RoomAvailableMessage=@RoomAvailableMessage,
				Lng=@Lng,
				Lat=@Lat
				WHERE NameMD5=@insertedMD5
			END
		ELSE
			BEGIN
				INSERT INTO  HotelClearedEntity
				(id,Lng,Lat,[Description],RoomAvailableMessage,Amenities,BaseCreateTime,BaseCreatorId,BaseVersion,BaseModifyTime,BaseModifierId,SourceWebSite,Name,NameMD5,PageUrl,MMTExclusive,Address,Star,MainImage,AmenitiesRating,UserRating,Warnning,Language)
				SELECT
			    id,Lng,Lat,[Description],RoomAvailableMessage,Amenities,BaseCreateTime,BaseCreatorId,BaseVersion,BaseModifyTime,BaseModifierId,SourceWebSite,Name,NameMD5,PageUrl,MMTExclusive,Address,Star,MainImage,AmenitiesRating,UserRating,Warnning,Language
				FROM inserted 
			END
	COMMIT TRANSACTION


END
GO

ALTER TABLE [dbo].[HotelEntity] ENABLE TRIGGER [HotelDataClearing]
GO


